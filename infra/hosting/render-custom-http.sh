#!/usr/bin/env bash
# Renders customHttp.yml for the branch Amplify is building.
#
# One hosting app serves every environment, each from its own git branch
# (infra/environments.json), and customHttp.yml is a file of the commit being
# built, so it cannot name one environment's API. The committed file holds
# production's values; this script, run by amplify.yml before anything is
# installed or built, rewrites the three environment specific lines from the
# branch's build environment, which Terraform sets per branch
# (infra/hosting.tf, local.site_build_environment):
#
#   connect-src   VITE_API_URL and https://cognito-idp.<VITE_AWS_REGION>.amazonaws.com,
#                 and https://<VITE_COGNITO_OAUTH_DOMAIN> while social sign-in is on
#                 (the site exchanges the sign-in code at its /oauth2/token)
#   media-src     'self' and https://*.s3.<VITE_AWS_REGION>.amazonaws.com
#   X-Robots-Tag  PHISHAI_ROBOTS_TAG ("all", or "noindex, nofollow" for a preview)
#
# It fails closed: a missing or malformed value, or a file where any of the
# three lines is missing or repeated, stops the build, so a site is never
# published with another environment's policy. With production's values the
# file is left byte for byte unchanged. Tested by
# .github/scripts/test_custom_http.py.
#
# Usage: render-custom-http.sh [path/to/customHttp.yml]
# (default: customHttp.yml at the root of the repository being built)
set -euo pipefail

file="${1:-$(git rev-parse --show-toplevel)/customHttp.yml}"
api="${VITE_API_URL:-}"
region="${VITE_AWS_REGION:-}"
robots="${PHISHAI_ROBOTS_TAG:-}"
# Optional: set by Terraform only while a social sign-in provider is enabled
# (infra/main.tf, site_build_environment).
oauth_domain="${VITE_COGNITO_OAUTH_DOMAIN:-}"

fail() {
  echo "render-custom-http: $*" >&2
  exit 1
}

[ -f "$file" ] || fail "$file does not exist."
# An https origin: one DNS name, no path, port, wildcard or trailing slash.
[[ "$api" =~ ^https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] ||
  fail "VITE_API_URL must be an https origin such as https://api.example.com, got '${api}'."
[[ "$region" =~ ^[a-z]{2}(-[a-z]+)+-[0-9]$ ]] ||
  fail "VITE_AWS_REGION must be an AWS Region such as us-east-1, got '${region}'."
# The Cognito prefix domain of this Region: <prefix>.auth.<region>.amazoncognito.com.
if [ -n "$oauth_domain" ]; then
  [[ "$oauth_domain" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?\.auth\.${region}\.amazoncognito\.com$ ]] ||
    fail "VITE_COGNITO_OAUTH_DOMAIN must be a Cognito prefix domain such as example.auth.${region}.amazoncognito.com, got '${oauth_domain}'."
fi
case "$robots" in
  "all" | "noindex, nofollow") ;;
  *) fail "PHISHAI_ROBOTS_TAG must be 'all' or 'noindex, nofollow', got '${robots}'." ;;
esac

connect_line='^ *connect-src [^;]*;$'
media_line='^ *media-src [^;]*;$'
robots_line="^ *- \{ key: X-Robots-Tag, value: '[^']*' \}$"
for pattern in "$connect_line" "$media_line" "$robots_line"; do
  count=$(grep -cE "$pattern" "$file" || true)
  [ "$count" = "1" ] || fail "$file must have exactly one line matching /$pattern/, found $count."
done

connect="${api} https://cognito-idp.${region}.amazonaws.com${oauth_domain:+ https://${oauth_domain}}"

rendered=$(mktemp)
trap 'rm -f "$rendered"' EXIT
# The values were validated above and contain no sed metacharacters ('#',
# '&' or '\'), so they are safe in the replacement text.
sed -E \
  -e "s#^( *)connect-src [^;]*;\$#\\1connect-src ${connect};#" \
  -e "s#^( *)media-src [^;]*;\$#\\1media-src 'self' https://*.s3.${region}.amazonaws.com;#" \
  -e "s#^( *- \\{ key: X-Robots-Tag, value: )'[^']*'( \\})\$#\\1'${robots}'\\2#" \
  "$file" >"$rendered"

for expected in \
  "connect-src ${connect};" \
  "media-src 'self' https://*.s3.${region}.amazonaws.com;" \
  "- { key: X-Robots-Tag, value: '${robots}' }"; do
  grep -qF -- "$expected" "$rendered" || fail "rendering did not produce '$expected'."
done

cat "$rendered" >"$file"
echo "render-custom-http: $file rendered for ${api} (${region})${oauth_domain:+, sign-in ${oauth_domain}}, X-Robots-Tag: ${robots}"
