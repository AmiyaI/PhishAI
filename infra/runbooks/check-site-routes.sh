#!/usr/bin/env bash
# Checks that a deployed site serves its single page app on a deep link, and
# optionally a static file as itself. One check for the dev runbook
# (verify-deep-link) and the production cutover (infra/README.md, First deploy
# of prod, step 7), so they cannot drift apart.
#
#   check-site-routes.sh <base-url> <deep-link-path> strict|legacy-gap [<file-path> <file-content-type>]
#
# Optional curl configuration (the basic auth credentials) is read from stdin,
# never from an argument; use `< /dev/null` for none.
#
# strict: the deep link, with and without a trailing slash, answers 200
# text/html with no redirect at all (redirects are not followed), and its body
# is the app: the same single app root and the same hashed entry script as
# <base-url>/ (the landing page, prerendered into the same shell, so its root
# holds the page and a deep link's root is empty; only the opening tag is compared).
# legacy-gap: only until the production cutover, while the app still has the
# legacy 404-200 rule. One redirect is followed at most, and only the
# trailing slash transition of the same address (the final address is the
# requested path with or without the slash, on the same origin); the final
# status is 200 or the known 404; the body is still the deployed index.
# A file, when given, is 200 with exactly that content type and no redirect.
# Any other answer, 3xx, 4xx, 5xx included, a transport error or a body that is
# not the deployed index fails.
set -euo pipefail

fail() {
  echo "check-site-routes: $1" >&2
  exit 1
}

if [ "$#" -ne 3 ] && [ "$#" -ne 5 ]; then
  echo "usage: $0 <base-url> <deep-link-path> strict|legacy-gap [<file-path> <file-content-type>]" >&2
  exit 2
fi
base=${1%/}
path=$2
mode=$3
case "$mode" in strict | legacy-gap) ;; *) fail "the mode is strict or legacy-gap, not $mode" ;; esac
case "$path" in /*[!/]) ;; *) fail "the deep link path must start with / and not end with one: $path" ;; esac
auth=$(cat)

# fetch <url> yes|no (follow one redirect): sets status, redirects, final, ctype, body.
fetch() {
  local args=(-sS --max-time 30) raw meta
  if [ "$2" = yes ]; then args+=(-L --max-redirs 1); fi
  raw=$(printf '%s\n' "$auth" | curl -K - "${args[@]}" -w '\n%{http_code} %{num_redirects} %{url_effective} %{content_type}' "$1") || fail "$1 did not answer"
  meta=${raw##*$'\n'}
  body=${raw%$'\n'*}
  read -r status redirects final ctype <<< "$meta"
}

# fingerprint <body>: the number of app roots and the hashed entry script.
fingerprint() {
  local roots script
  roots=$(printf '%s\n' "$1" | awk '{ n += gsub(/<div id="root"[^>]*>/, "&") } END { print n + 0 }')
  script=$(printf '%s\n' "$1" | grep -oE 'src="[^"]*/assets/[^"]+\.js"' | head -n 1 || true)
  echo "$roots $script"
}

fetch "$base/" no
if [ "$status $redirects" != "200 0" ]; then fail "$base/ answered $status with $redirects redirects, not 200 with none"; fi
case "$ctype" in text/html*) ;; *) fail "$base/ is $ctype, not text/html" ;; esac
index=$(fingerprint "$body")
case "$index" in "1 src="*) ;; *) fail "$base/ is not the app's index: expected one app root and a hashed entry script, found: $index" ;; esac

check_deep_link() {
  local requested=$1 follow=$2 label
  fetch "$base$requested" "$follow"
  label="$base$requested: $status, $redirects redirects, final $final"
  if [ "$follow" = no ] && [ "$status $redirects" != "200 0" ]; then fail "$label: expected 200 with no redirect"; fi
  case "$ctype" in text/html*) ;; *) fail "$label, content type $ctype, not text/html" ;; esac
  if [ "$(fingerprint "$body")" != "$index" ]; then fail "$label: the body is not the deployed index (app root and entry script differ from $base/)"; fi
  if [ "$follow" = no ]; then
    echo "$requested: 200 text/html, no redirect, the deployed index"
    return 0
  fi
  case "$final" in
    "$base$path" | "$base$path/") ;;
    *) fail "$label: a redirect may only add or drop the trailing slash of the same address" ;;
  esac
  case "$status" in
    200) echo "$requested: 200 text/html, the deployed index: the final rewrite rule is already live" ;;
    404) echo "KNOWN GAP, accepted until the production cutover: $requested is answered with 404 ($redirects redirect) by the legacy 404-200 rule; the body is the deployed index" ;;
    *) fail "$label: expected 200 or, until the cutover, the legacy 404" ;;
  esac
}

if [ "$mode" = strict ]; then
  check_deep_link "$path" no
  check_deep_link "$path/" no
else
  check_deep_link "$path" yes
fi

if [ "$#" -eq 5 ]; then
  fetch "$base$4" no
  if [ "$status $redirects" != "200 0" ]; then fail "$base$4 answered $status with $redirects redirects, not 200 with none"; fi
  case "$ctype" in "$5"*) echo "$4: 200 $5" ;; *) fail "$base$4 is $ctype, not $5" ;; esac
fi
