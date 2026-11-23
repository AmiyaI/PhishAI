#!/usr/bin/env bash
# Build the Lambda deployment package for python3.14 on arm64.
#
# Output: backend/dist/lambda.zip, plus dist/lambda.zip.sha256.
# Dependencies come from the committed uv.lock with hashes enforced, as
# manylinux2014 aarch64 wheels only, so the package matches the Lambda runtime
# regardless of the machine that builds it. The phishai package goes in from its
# built wheel, so only files the package declares are shipped (no stray local
# files). The zip is reproducible: same lockfile and source give the same bytes,
# and the build fails if any file in it mentions the build machine's paths.
set -euo pipefail

PIP_VERSION="26.3"
PYTHON_VERSION="3.14"
PLATFORM="manylinux2014_aarch64"

backend_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build_root="${backend_dir}/build"
build_dir="${build_root}/lambda"
wheel_dir="${build_root}/wheel"
dist_dir="${backend_dir}/dist"
requirements="${build_root}/requirements.txt"

cd "${backend_dir}"
rm -rf "${build_root}" "${dist_dir}"
mkdir -p "${build_dir}" "${wheel_dir}" "${dist_dir}"

uv export --frozen --no-dev --no-emit-project --format requirements.txt \
  --output-file "${requirements}" >/dev/null

uv run --isolated --no-project --python "${PYTHON_VERSION}" --with "pip==${PIP_VERSION}" -- \
  python -m pip install \
    --quiet \
    --disable-pip-version-check \
    --no-compile \
    --no-deps \
    --require-hashes \
    --only-binary=:all: \
    --platform "${PLATFORM}" \
    --implementation cp \
    --python-version "${PYTHON_VERSION}" \
    --target "${build_dir}" \
    --requirement "${requirements}"

# Console scripts cannot run in Lambda and embed the build interpreter's path,
# which would make the package depend on the machine that built it.
rm -rf "${build_dir}/bin"
find "${build_dir}" -path "*.dist-info/RECORD" -exec sed -i.orig '/^\.\.\/\.\.\/bin\//d' {} +
find "${build_dir}" -name "RECORD.orig" -delete

# The project itself: build its wheel and unpack it. Unpacking (rather than
# pip installing the file) writes no direct_url.json, which would record the
# wheel's absolute path on this machine.
uv build --wheel --out-dir "${wheel_dir}" --quiet
wheels=("${wheel_dir}"/phishai-*.whl)
if [[ ${#wheels[@]} -ne 1 ]]; then
  echo "expected exactly one phishai wheel, found ${#wheels[@]}" >&2
  exit 1
fi
uv run --isolated --no-project --python "${PYTHON_VERSION}" -- \
  python -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' \
  "${wheels[0]}" "${build_dir}"

find "${build_dir}" -name "__pycache__" -type d -prune -exec rm -rf {} +

for required in phishai/handler.py phishai/data/demo_scenarios.json; do
  if [[ ! -f "${build_dir}/${required}" ]]; then
    echo "${required} is missing from the package" >&2
    exit 1
  fi
done
for machine_path in "${backend_dir}" "${HOME}"; do
  if grep -rIlF -- "${machine_path}" "${build_dir}" >&2; then
    echo "the files above mention ${machine_path}; the package must not depend on this machine" >&2
    exit 1
  fi
done

uv run --isolated --no-project --python "${PYTHON_VERSION}" -- \
  python "${backend_dir}/scripts/zip_reproducible.py" "${build_dir}" "${dist_dir}/lambda.zip"

(cd "${dist_dir}" && shasum -a 256 lambda.zip > lambda.zip.sha256)
cat "${dist_dir}/lambda.zip.sha256"
