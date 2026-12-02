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

# A real X handle in a public repo names a real person. The examples use
# obvious placeholders; anything else is a leak waiting to happen. This is
# an allowlist on purpose - a denylist cannot know tomorrow's handle.
echo "real account identifiers"
ALLOWED="alpha_account bravo_account charlie_x delta delta_account delta_dev \
echo_ops epsilon follower_one follower_two gamma handle name new_account \
old_account post_author post_author_a post_author_b post_author_c \
post_author_d source_account source_user dest_account dest_user user v4 v5 \
explore home i"
leaked=0
candidates="$(git grep -ohE '@[A-Za-z0-9_]{2,30}|x\.com/[A-Za-z0-9_]+' -- \
  '*.md' '*.py' '*.sh' '*.mjs' '*.txt' '*.json' '*.yml' 2>/dev/null \
  | sed -E 's/^@//; s#^x\.com/##' | sort -u)"
for c in $candidates; do
  case " $ALLOWED " in
    *" $c "*) ;;
    *) echo "  FAIL handle not on the allowlist: $c"; leaked=1 ;;
  esac
done
if [ "$leaked" -eq 0 ]; then echo "  ok   every handle is a placeholder"; else status=1; fi

# Tweet ids are long numbers. The examples use two fake ones; anything else
# is a real tweet pointed at.
if git grep -nE '[0-9]{15,}' -- '*.md' '*.py' '*.sh' '*.mjs' '*.txt' '*.json' '*.yml' \
   ':!tests/check-no-secrets.sh' 2>/dev/null \
   | grep -v '100000000000000000'; then
  echo "  FAIL a number that long is probably a real tweet id"
  status=1
else
  echo "  ok   no real tweet ids"
fi

exit "$status"
