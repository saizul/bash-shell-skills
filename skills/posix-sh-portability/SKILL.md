---
name: posix-sh-portability
description: Make shell scripts run on dash, BusyBox ash, Alpine, macOS and the BSDs. A deterministic checker finds bashisms in /bin/sh scripts ([[ ]], arrays, function keyword, == in test, $'...', here-strings, &> redirects, source, let/((, process substitution, brace expansion, ${var//x/y}, ${var:0:1}, $RANDOM, echo -e, read -p, pushd, trap ERR) and GNU-only command options (sed -i, date -d, grep -P, readlink -f, stat -c, find -printf, xargs -r, sort -V, base64 -w, getopt, tac/timeout/sha256sum), each with a portable rewrite. Use when a script fails with "[[ not found", "Bad substitution", "redirection unexpected", "source not found" errors, works in bash but not in Docker/Alpine/Ubuntu sh, works on Linux but not macOS (or the reverse), or when the user asks to make a script POSIX or portable.
license: MIT
compatibility: Python 3.8+ standard library only. Testing the rewritten script needs dash or busybox (optional).
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# POSIX sh portability

Goal: a script that behaves the same under dash, BusyBox ash, bash in POSIX mode and
macOS/BSD userland, or a clear decision to require bash instead.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- Errors such as `[[: not found`, `Bad substitution`, `Syntax error: "(" unexpected`,
  `redirection unexpected`, `source: not found`, `Illegal option -o pipefail`
- A script works locally (bash, macOS) but fails in CI, Docker, Alpine or Debian/Ubuntu `/bin/sh`
- `sed -i`, `date -d`, `grep -P` or `readlink -f` behave differently on macOS and Linux
- "Make this POSIX", "make it run on BusyBox", "remove bashisms"

## When not to use

- General safety review (quoting, rm -rf, errexit): `shell-script-lint`
- The script needs arrays, `[[ =~ ]]` or associative maps heavily: change the shebang to
  `#!/usr/bin/env bash` and document bash as a dependency instead of contorting it
- Makefile recipes (they run with `/bin/sh` too): `task-runner-review`

## Workflow

1. **Decide the target.** Ask (or infer from the Dockerfile/CI) where it runs:
   dash (Debian/Ubuntu `/bin/sh`), BusyBox (Alpine, embedded), macOS `/bin/sh` (bash 3.2 in
   POSIX mode, BSD tools), or "any POSIX". If bash is available everywhere and the script
   is bash-heavy, recommend `#!/usr/bin/env bash` and stop.
2. **Run the checker (read-only).**
   ```bash
   python3 scripts/check_portability.py install.sh
   python3 scripts/check_portability.py bin/ --json
   python3 scripts/check_portability.py build.sh --assume-sh     # porting a bash script to sh
   python3 scripts/check_portability.py install.sh --no-gnu      # only shell syntax
   ```
   `PX...` ids are shell bashisms (checked on `#!/bin/sh`, dash, ash or no shebang),
   `GNU...` ids are GNU-vs-BSD command differences (checked on every script).
   Exit 1 = findings at or above `--fail-on` (default `medium`).
3. **Rewrite each finding** with the portable form from
   [references/bashism-alternatives.md](references/bashism-alternatives.md) and
   [references/gnu-bsd-differences.md](references/gnu-bsd-differences.md). Preserve
   behaviour: arrays usually become `set -- ...` with `"$@"`, or a newline-separated list
   read with `while IFS= read -r`.
4. **Check the parts a regex cannot see**: `echo` with backslashes (use `printf`), `local`
   (fine for dash/ash, not for ksh93), `test -a/-o` (use `&&`/`||` between `[ ]`), arithmetic
   on numbers with leading zeros, `read` without `-r`, `$((...))` with `++`.
5. **Verify with real shells** when available, and give the user the commands:
   ```bash
   dash -n script.sh && dash script.sh --help
   busybox sh script.sh --help          # or: docker run --rm -v "$PWD:/w" -w /w alpine sh script.sh --help
   bash --posix script.sh --help
   shellcheck -s sh script.sh           # if installed
   ```
   `-n` only checks syntax; run the script's own tests or a dry run too.
6. **Re-run the checker** and report the remaining findings that were accepted on
   purpose (suppress them with `# portability: disable=PX016` and a reason).

## Output

```
install.sh (sh): 6 findings -> 0 after the rewrite

line 4   [[ -n "$1" ]]              -> [ -n "${1:-}" ]
line 9   ${name^^}                  -> $(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')
line 11  files=(a b c)              -> set -- a b c; for f in "$@"
line 12  source ./lib.sh            -> . ./lib.sh
line 25  sed -i 's/a/b/' f          -> sed 's/a/b/' f > f.tmp && mv f.tmp f
line 26  date -d yesterday +%F      -> needs GNU date: documented as a requirement, or computed in awk

Tested: dash -n OK, busybox sh install.sh --help OK.
```
