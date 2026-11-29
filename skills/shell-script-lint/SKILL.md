---
name: shell-script-lint
description: Review bash and sh scripts for safety bugs with a deterministic, offline linter - missing set -euo pipefail, unquoted variables, rm -rf $VAR without a guard, cd without a failure check, backticks, curl | sh, eval, useless cat, parsing ls, read without -r, fixed /tmp names, chmod 777, mktemp without trap, local x=$(cmd), find | xargs without -print0. Optionally merges ShellCheck results when it is installed (never required). Text or JSON output and CI exit codes. Use when the user shares a .sh/.bash file or shell snippet, asks to review, harden or "make this script safe", sees word-splitting or globbing bugs, or wants a pre-commit/CI check for shell scripts.
license: MIT
compatibility: Python 3.8+ standard library only. ShellCheck is optional and used only with --shellcheck.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Shell script lint

Static, read-only review of shell scripts. The script finds the mechanical bugs; you add
judgement about what the script is meant to do and rewrite the risky parts.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- The user pastes or attaches a shell script (`#!/bin/bash`, `#!/bin/sh`, `*.sh`) and asks for a review
- "Is this script safe?", "harden this", "why does it break on file names with spaces?"
- Deploy, backup, install or cleanup scripts that delete or move files
- Adding a lint step for shell scripts to CI or pre-commit

## When not to use

- Making a `#!/bin/sh` script run on dash/BusyBox/macOS: `posix-sh-portability`
- Writing a new script from scratch: `bash-script-template` (then lint the result here)
- Crontab entries and scheduled jobs: `cron-safe-scripts`
- Makefile / justfile recipes: `task-runner-review`
- `.bashrc` / `.zshrc`: `dotfiles-review`

## Workflow

1. **Get the script into a file.** Do not run it to "see what happens". If the user pasted
   it, save it to a temporary file and lint that.
2. **Run the linter (read-only).**
   ```bash
   python3 scripts/shell_lint.py deploy.sh
   python3 scripts/shell_lint.py bin/ --json                # folder: *.sh and files with a shell shebang
   python3 scripts/shell_lint.py deploy.sh --fail-on high   # CI gate
   python3 scripts/shell_lint.py deploy.sh --shellcheck     # also ShellCheck, if installed
   ```
   Exit 1 = findings at or above `--fail-on` (default `medium`), 2 = unreadable input.
   `--shellcheck` prints a note and continues when ShellCheck is missing; never ask the user
   to install it just for this.
3. **Triage in this order** (each check, why it matters and known false positives:
   [references/checks.md](references/checks.md)):
   1. `SH004` rm -r on a variable path and `SH007` curl | sh: data loss and remote code.
      Fix these even if the user only asked about something else.
   2. `SH002` no errexit, `SH005` unchecked cd, `SH017` no pipefail: the script continues
      in a broken state. Read [references/strict-mode.md](references/strict-mode.md) before
      adding `set -euo pipefail` to an existing script: it changes behaviour.
   3. `SH003` unquoted expansions, `SH010` parsing ls, `SH016` find | xargs: break on spaces,
      globs and newlines in names.
   4. `SH008` eval, `SH012` fixed /tmp names, `SH013` chmod 777: injection and local attacks.
      `SH019` `sudo cmd > /etc/file`: the redirect is opened without root; use `sudo tee`.
   5. Style and robustness: backticks, read -r, useless cat, mktemp without trap.
4. **Read the script yourself** for what a linter cannot see: destructive commands without
   a dry-run or confirmation, missing argument validation, secrets in arguments (visible in
   `ps`), race conditions, wrong assumptions about the working directory.
5. **Propose the fix as a diff or a corrected script.** Keep behaviour the same unless the
   user agrees to a change. Explain every behaviour change (for example "set -e now stops
   the script when `grep` finds nothing; I added `|| true` where that is expected").
   Do not execute the script or the fixed version unless the user asks.
6. **Re-run the linter** on the fixed file and show the before/after counts. A finding that
   is intentional gets an inline `# shell-lint: disable=SH003` with a reason.

## Suppressions

- Line (or the line above): `# shell-lint: disable=SH003,SH006`
- Whole file: `# shell-lint: disable-file=SH009`
- Command line: `--ignore SH006,SH009`, `--min-severity low`

## CI usage

```yaml
- run: python3 path/to/shell_lint.py scripts/ --fail-on medium
```

## Output

```
deploy.sh: 3 high, 6 medium, 2 low

HIGH  line 7   rm -rf $TARGET/*: empty TARGET deletes /* -> rm -rf -- "${TARGET:?}"/*
HIGH  line 14  curl ... | sudo bash -> download, verify sha256, then run
MED   line 1   no set -e -> set -euo pipefail (and '|| true' on the grep at line 13)
MED   line 6   cd $BUILD_DIR unchecked and unquoted -> cd -- "$BUILD_DIR" || exit 1
MED   line 9   for f in $(ls *.tar.gz) -> for f in ./*.tar.gz; do [ -e "$f" ] || continue
...
Corrected script below (diff), behaviour changes listed under it.
```
