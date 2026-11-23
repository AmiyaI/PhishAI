#!/usr/bin/env bash
# Build the Lambda deployment package for python3.14 on arm64.
#
# Output: backend/dist/lambda.zip, plus dist/lambda.zip.sha256.
# Dependencies come from the committed uv.lock with hashes enforced, as
# manylinux2014 aarch64 wheels only, so the package matches the Lambda runtime
# regardless of the machine that builds it. The zip is reproducible: same
# lockfile and source give the same bytes.
set -euo pipefail

PIP_VERSION="26.3"
PYTHON_VERSION="3.14"
PLATFORM="manylinux2014_aarch64"

backend_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build_dir="${backend_dir}/build/lambda"
dist_dir="${backend_dir}/dist"
requirements="${backend_dir}/build/requirements.txt"

cd "${backend_dir}"
rm -rf "${backend_dir}/build" "${dist_dir}"
mkdir -p "${build_dir}" "${dist_dir}"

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

cp -R "${backend_dir}/src/phishai" "${build_dir}/phishai"
find "${build_dir}" -name "__pycache__" -type d -prune -exec rm -rf {} +

uv run --isolated --no-project --python "${PYTHON_VERSION}" -- \
  python "${backend_dir}/scripts/zip_reproducible.py" "${build_dir}" "${dist_dir}/lambda.zip"

(cd "${dist_dir}" && shasum -a 256 lambda.zip > lambda.zip.sha256)
cat "${dist_dir}/lambda.zip.sha256"
