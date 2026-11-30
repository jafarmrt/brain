#!/usr/bin/env python3
"""Refuse to commit data files or screenshots (they are confidential).

Run by the pre-commit hook in .githooks/; enable it once per clone with
    git config core.hooksPath .githooks
"""

import subprocess
import sys

BLOCKED_SUFFIXES = (
    ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".parquet", ".sqlite3", ".db",
    ".dump", ".bak", ".png", ".jpg", ".jpeg", ".pdf",
)
BLOCKED_DIRS = ("data/",)


def staged_files():
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        check=True, capture_output=True, text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def main():
    bad = [
        path for path in staged_files()
        if path.lower().endswith(BLOCKED_SUFFIXES) or path.startswith(BLOCKED_DIRS) or "/data/" in path
    ]
    if bad:
        print("Commit blocked: these files may contain confidential data:", file=sys.stderr)
        for path in bad:
            print(f"  {path}", file=sys.stderr)
        print("Remove them from the commit (git restore --staged <file>).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
