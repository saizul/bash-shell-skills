# AGENTS.md

Guidance for Codex CLI and other coding agents that use or work on this repository.

## Using the skills

The skills live in `skills/<name>/SKILL.md` and follow the Agent Skills format. Codex
discovers them when they are copied to `~/.agents/skills/` or `.agents/skills/` (see
README "Install"). If you are reading this file inside the repository instead:

1. Pick the skill whose `description` matches the user's request:

   | Request is about | Skill |
   | --- | --- |
   | reviewing or hardening a bash/sh script, quoting, rm -rf, set -e | `shell-script-lint` |
   | `#!/bin/sh`, dash, BusyBox, Alpine, macOS vs Linux command differences | `posix-sh-portability` |
   | writing a new script, argument parsing, logging, traps, locking | `bash-script-template` |
   | crontab entries, jobs that do not run, overlapping runs, systemd timers | `cron-safe-scripts` |
   | awk, sed, grep, jq, CSV, log parsing one-liners | `text-processing-recipes` |
   | `.bashrc`, `.zshrc`, `.profile`, PATH, slow shell startup | `dotfiles-review` |
   | Makefile, `*.mk`, justfile tasks | `task-runner-review` |
   | bulk rename, deleting old files, rsync --delete, sed -i on many files | `safe-file-operations` |

2. Read that `SKILL.md` completely and follow its Workflow section in order.
3. Paths such as `scripts/x.py`, `references/y.md` and `assets/z.sh` are relative to the
   skill folder. `${CLAUDE_SKILL_DIR}` in the text means that folder; Codex does not expand it.
4. Read files in `references/` only when a workflow step points to them.

## Safety rules (apply to every skill)

- Never run a script, Makefile target, crontab entry or startup file just to inspect it.
  The checkers parse files; they do not execute them.
- Changes to files, crontabs (`crontab FILE` replaces the whole crontab), system services
  or shell startup files are shown as a diff or exact command first and applied only after
  the user confirms.
- `safe_ops.py` without `--apply` is a dry run. Permanent deletion (`--apply --delete`,
  `rm -rf`, `find -delete`, `rsync --delete`) needs an explicit confirmation after the user
  has seen the list of affected files.
- Never print, paste or commit secrets found in dotfiles or scripts. Report the variable
  name and line only, and tell the user to rotate the secret.
- Prefer reversible operations: quarantine over delete, `.bak` copies, undo logs, git commits.

## Working on this repository

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python tools/validate_skills.py   # frontmatter, sections, links, assets, marketplace listing
ruff check . && ruff format --check .
pytest
```

- Scripts: Python 3.8+ standard library only, `#!/usr/bin/env python3`, `argparse` with
  `--help`, `--json` where output is structured, exit 0/1/2 (ok / findings / error).
- Scripts must stay standalone (one file each, no shared module) so a single skill folder
  can be copied on its own. `shell_lint.py` and `check_portability.py` share a small
  lexer by copy; change both together.
- Every script needs tests in `tests/test_<skill_with_underscores>.py`. Fixtures are in
  `tests/fixtures/<kind>/` (scripts, cron, dotfiles, taskfiles, text). Use `example.com`,
  documentation IPs (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) and fake secrets built
  in test code so secret scanners do not match the repository.
- Keep each `SKILL.md` under 400 lines; move detail to `references/`.
- A new skill must be added to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the
  README table, the table above and `CHANGELOG.md`. The validator enforces the manifest.
