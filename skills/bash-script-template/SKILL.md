---
name: bash-script-template
description: Generate a new bash or POSIX sh script from a tested skeleton instead of writing one from memory - strict mode (set -Eeuo pipefail), usage/--help, long and short options (--name value and --name=value), required positional arguments with exit code 2 on misuse, leveled logging to stderr, --dry-run and --verbose, a temp directory cleaned up by an EXIT trap, ERR trap with line numbers, and optional single-instance locking (flock with an mkdir fallback for macOS). The generator never overwrites files without --force. Use when the user asks to write, scaffold or start a shell script, CLI wrapper, deploy/backup/maintenance script, or wants argument parsing, logging, traps or cleanup added to a script.
license: MIT
compatibility: Python 3.8+ standard library only to generate. Generated scripts need bash 3.2+ (macOS default works) or any POSIX sh with --posix.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Bash script template

Start every new script from the generator, then fill in `main()`. The skeleton already
handles the parts people get wrong: argument parsing, errors, cleanup and dry runs.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Write a script that ...", "scaffold a bash CLI", "I need a backup/deploy script"
- Adding `--help`, option parsing, logging, `--dry-run`, traps or locking to a script
- Turning a list of shell commands from a README into a reusable script

## When not to use

- Reviewing an existing script: `shell-script-lint`
- A one-off command or a two-line alias: just write the command
- Anything that needs JSON, HTTP APIs, retries with backoff and real data structures over
  a few hundred lines: suggest Python instead and say why
- Scheduled jobs: generate here, then wrap with `cron-safe-scripts`

## Workflow

1. **Gather the interface.** Ask (or infer) the script name, a one-line description, the
   required arguments, options that take values, boolean flags, whether it must be POSIX sh
   (Alpine/BusyBox/Docker `sh`), and whether two copies must never run at once (`--lock`).
2. **Generate the skeleton.**
   ```bash
   python3 scripts/new_script.py --name sync-photos --desc "Copy new photos to the NAS" \
     --arg "src:source folder" --arg "dest:target folder" \
     --option "exclude:glob to skip" --flag "delete:remove files missing in src" \
     --lock --output sync-photos.sh
   python3 scripts/new_script.py --name healthcheck --posix --output healthcheck.sh   # /bin/sh version
   python3 scripts/new_script.py --name x --arg file > /dev/stdout                     # print only
   ```
   Names are lowercase-with-hyphens; options become UPPER_SNAKE variables (`--dry-run`,
   `--verbose`, `--quiet`, `--help` are built in). Exit 2 means a usage error or that the
   output file exists (`--force` overwrites).
3. **Write `main()`.** Rules for the body (more in [references/patterns.md](references/patterns.md)):
   - Wrap every command that changes something in `run` so `--dry-run` shows it:
     `run rsync -a -- "$SRC/" "$DEST/"`. Pass arguments separately, never one string.
   - Quote every expansion; use arrays (bash) to build optional arguments.
   - Validate inputs early: `[[ -d $SRC ]] || die "not a directory: $SRC"`.
   - Put temporary files in `$TMP_DIR`; the EXIT trap removes it.
   - Data goes to stdout, logs to stderr (`info`, `warn`, `debug`, `die`).
   - Ask before destructive steps when stdin is a terminal, and offer `--yes` for automation.
4. **Check the result.**
   ```bash
   bash -n sync-photos.sh            # or: sh -n for --posix
   ./sync-photos.sh --help
   ./sync-photos.sh --dry-run -v SRC DEST
   ```
   If the `shell-script-lint` skill is installed, run its linter on the file; if ShellCheck
   is installed, run `shellcheck sync-photos.sh`. Both should be clean.
5. **Hand over** the script with the commands to try it in dry-run mode first.

## Output

```
Created sync-photos.sh (bash, 139 lines, executable)

  ./sync-photos.sh --help
  ./sync-photos.sh --dry-run -v ~/Pictures /mnt/nas/photos   # shows the rsync command only
  ./sync-photos.sh ~/Pictures /mnt/nas/photos

main() copies with rsync -a --exclude "$EXCLUDE", adds --delete only with --delete,
and refuses to run when DEST is not a mounted directory.
bash -n: OK, shellcheck: clean.
```
