#!/usr/bin/env bash
# Fail the build if a tracked file looks like it carries an account secret or
# a piece of the user's real data.
#
# This tool drives the user's own signed-in browser. A commit that swept up a
# cookie jar, a session token or a list of the user's bookmarks would be a
# leak, so the CI checks for that shape of thing on every push.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

status=0

echo "secret-like patterns"
if git grep -nIE '(auth_token|bearer [A-Za-z0-9._-]{20,}|gho_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)' -- . \
     ':!tests/check-no-secrets.sh' ':!CHANGELOG.md' ':!README*.md'; then
  echo "  FAIL something above looks like a credential"
  status=1
else
  echo "  ok   no credential-shaped strings"
fi

echo "account data in the repository"
if git ls-files | grep -E '(^|/)(progress|work)/|bookmarks\.csv$|^following\.json$|export_following\.json$|\.skill$'; then
  echo "  FAIL migration state must not be tracked - it lists your accounts and bookmarks"
  status=1
else
  echo "  ok   no migration state is tracked"
fi

echo "profile copies"
if git ls-files | grep -Ei 'DevToolsActivePort|Cookies$|Login Data|profile_source'; then
  echo "  FAIL a Chrome profile was committed"
  status=1
else
  echo "  ok   no Chrome profile material"
fi

exit "$status"
