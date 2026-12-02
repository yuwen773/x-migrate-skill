#!/usr/bin/env python3
"""Validate the skill and build the distributable .skill file.

    python scripts/build_skill.py            # validate + build into dist/
    python scripts/build_skill.py --check    # validate only

Self-contained on purpose: CI should not depend on a tool that lives in
somebody's ~/.claude directory. PyYAML is used when it is available and a
small parser covers the two fields we care about when it is not.
"""

import io
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKILL_DIR = os.path.join(ROOT, "skills", "x-migrate")
DIST = os.path.join(ROOT, "dist")

PROBLEMS = []


def fail(message):
    PROBLEMS.append(message)
    print("  FAIL %s" % message)


def ok(message):
    print("  ok   %s" % message)


def read_frontmatter(text):
    """Return (name, description) from a SKILL.md frontmatter block."""
    if not text.startswith("---"):
        return None, None
    end = text.find("\n---", 3)
    if end == -1:
        return None, None
    block = text[3:end]
    try:
        import yaml  # optional
        data = yaml.safe_load(block) or {}
        return data.get("name"), data.get("description")
    except ImportError:
        pass
    name = description = None
    lines = block.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("description:"):
            rest = line.split(":", 1)[1].strip()
            if rest in (">-", ">", "|", "|-"):
                parts = []
                for follow in lines[i + 1:]:
                    if follow.startswith(("  ", "\t")):
                        parts.append(follow.strip())
                    else:
                        break
                description = " ".join(parts)
            else:
                description = rest
    return name, description


def main():
    check_only = "--check" in sys.argv

    print("structure")
    skill_md = os.path.join(SKILL_DIR, "SKILL.md")
    if not os.path.isfile(skill_md):
        fail("skills/x-migrate/SKILL.md is missing")
        return 1
    ok("skills/x-migrate/SKILL.md exists")

    for rel in ("scripts/xm.py", "scripts/cdp.py", "scripts/cdp-bridge.mjs",
                "scripts/test-hook.mjs", "references/setup.md",
                "references/rate-limits.md", "references/formats.md"):
        if not os.path.isfile(os.path.join(SKILL_DIR, rel)):
            fail("skills/x-migrate/%s is missing" % rel)
    if not PROBLEMS:
        ok("every script and reference is present")

    print("frontmatter")
    text = io.open(skill_md, encoding="utf-8").read()
    name, description = read_frontmatter(text)
    if not name:
        fail("frontmatter has no name")
    elif name != "x-migrate":
        fail("frontmatter name is %r, expected 'x-migrate'" % name)
    else:
        ok("name is %r" % name)

    if not description:
        fail("frontmatter has no description")
    else:
        ok("description is %d characters" % len(description))
        if len(description) > 1024:
            fail("description is longer than 1024 characters")
        lowered = description.lower()
        for word in ("when", "use"):
            if word not in lowered:
                fail("description does not say %r when to use the skill" % word)
        if len(description) < 80:
            fail("description is too thin to trigger reliably")

    print("hygiene")
    for name_ in ("README.md", "CHANGELOG.md", "README.en.md"):
        if os.path.isfile(os.path.join(SKILL_DIR, name_)):
            fail("skills/x-migrate/%s must not live inside the skill - it is noise in the "
                 "agent's context window" % name_)
    if not any(os.path.isfile(os.path.join(SKILL_DIR, n))
               for n in ("README.md", "CHANGELOG.md")):
        ok("no README or CHANGELOG inside the skill directory")

    # A __pycache__ appears as soon as the tests import the CLI. It is a build
    # artifact, so it is cleaned rather than treated as a defect - the package
    # never includes it either.
    for folder, dirs, _files in os.walk(SKILL_DIR):
        for d in list(dirs):
            if d == "__pycache__":
                import shutil
                shutil.rmtree(os.path.join(folder, d), ignore_errors=True)
                dirs.remove(d)
                print("  ok   removed %s" % os.path.join(folder, d).replace(ROOT + os.sep, ""))

    if PROBLEMS:
        print("\n%d problem(s) found" % len(PROBLEMS))
        return 1
    print("\nskill is valid")

    if check_only:
        return 0

    print("\nbuilding the package")
    if not os.path.isdir(DIST):
        os.makedirs(DIST)
    target = os.path.join(DIST, "x-migrate.skill")
    if os.path.exists(target):
        os.remove(target)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder, _dirs, files in os.walk(SKILL_DIR):
            for f in files:
                if f.endswith(".pyc") or "__pycache__" in folder:
                    continue
                full = os.path.join(folder, f)
                rel = os.path.join("x-migrate", os.path.relpath(full, SKILL_DIR))
                zf.write(full, rel)
    print("wrote %s (%d bytes)" % (target, os.path.getsize(target)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
