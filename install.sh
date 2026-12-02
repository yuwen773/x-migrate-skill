#!/usr/bin/env bash
# Install the skill into ~/.claude/skills/x-migrate (or %USERPROFILE%\.claude\skills\x-migrate).
#
# The skill payload lives in skills/x-migrate/ so that this repository can carry a README
# and a license without them ending up inside the installed skill - an Agent
# reads everything in the skill directory, and a README there is just noise in
# its context window.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_ROOT="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
TARGET="$TARGET_ROOT/x-migrate"

if [ ! -d "$HERE/skills/x-migrate" ]; then
  echo "error: skills/x-migrate/ not found next to install.sh" >&2
  exit 1
fi

mkdir -p "$TARGET_ROOT"

if [ -e "$TARGET" ]; then
  echo "updating existing install at $TARGET"
  # Replace the payload, keep anything else that is already there.
  for entry in "$HERE/skills/x-migrate/"*; do
    name="$(basename "$entry")"
    rm -rf "${TARGET:?}/$name"
    cp -r "$entry" "$TARGET/$name"
  done
else
  cp -r "$HERE/skills/x-migrate" "$TARGET"
fi

rm -rf "$TARGET/scripts/__pycache__"

echo "installed to $TARGET"
echo
echo "next:"
echo "  cd \"$TARGET\""
echo "  node scripts/test-hook.mjs        # self-check"
echo "  python scripts/xm.py profiles      # which Chrome profile is which account"
