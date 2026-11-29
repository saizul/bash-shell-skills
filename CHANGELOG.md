# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `shell-script-lint`: `SH019` reports `sudo cmd > file` / `>> file` / `2> file`, where the
  shell opens the file as the current user before sudo runs, and suggests `sudo tee` or
  `sudo sh -c`. Redirects to `/dev/null`, `/dev/std*`, `/dev/tty` and `>&N` are ignored.

## [0.1.0] - 2026-11-28

### Added

- `shell-script-lint`: `shell_lint.py` with 17 checks (errexit, quoting, `rm -r` on
  variable paths, unchecked `cd`, backticks, `curl | sh`, `eval`, useless cat, parsing `ls`,
  `read` without `-r`, fixed `/tmp` names, world-writable chmod, mktemp without trap,
  masked exit status, `find | xargs` without `-print0`, missing pipefail), heredoc- and
  quote-aware lexing, inline suppressions and optional ShellCheck integration.
- `posix-sh-portability`: `check_portability.py` with 24 bashism rules and 12 GNU vs
  BSD/macOS/BusyBox command rules, rewrite tables for each.
- `bash-script-template`: `new_script.py` generating bash or POSIX sh skeletons with
  option parsing, logging, `--dry-run`, traps, temp dir cleanup and locking.
- `cron-safe-scripts`: `cron_check.py` (schedule validation, descriptions, next run times,
  14 cron pitfalls) and the POSIX `cron-wrapper.sh` asset; systemd timer guide.
- `text-processing-recipes`: `field_preview.py` (format, delimiter and field detection,
  CRLF/BOM/quoted delimiter/ragged row warnings, command suggestions) and awk, sed, jq,
  CSV and pipeline references.
- `dotfiles-review`: `dotfiles_audit.py` (secrets, PATH, curl | sh, non-interactive
  output, set -e, slow init, missing sources, aliases, umask, permissions, wrong-shell
  syntax) and a startup file load-order reference.
- `task-runner-review`: `taskfile_lint.py` with 13 Makefile and 8 justfile checks, safe
  Makefile and justfile starters.
- `safe-file-operations`: `safe_ops.py` (dry-run-first rename, prune to quarantine,
  backup, undo) and a safe command reference.
- Claude Code plugin marketplace manifest, `tools/validate_skills.py`, CI and release workflows.

[Unreleased]: https://github.com/saizul/bash-shell-skills/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/saizul/bash-shell-skills/releases/tag/v0.1.0
