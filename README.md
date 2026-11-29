# bash-shell-skills

[![CI](https://github.com/saizul/bash-shell-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/saizul/bash-shell-skills/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/saizul/bash-shell-skills?sort=semver)](https://github.com/saizul/bash-shell-skills/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/saizul/bash-shell-skills?style=social)](https://github.com/saizul/bash-shell-skills/stargazers)

**Agent Skills that help Claude Code and Codex write shell scripts that do not delete the wrong folder - safe, portable bash and sh, cron jobs, one-liners, dotfiles and Makefiles, checked by tested offline scripts.**

Eight skills for the shell work that comes up every week: reviewing a script before it
runs on a server, making `#!/bin/sh` actually work on Alpine and macOS, starting a new
script with proper argument parsing and cleanup, fixing cron jobs that "work in the
terminal", writing awk/sed/jq that handles real data, cleaning up `.zshrc`, reviewing
Makefiles and justfiles, and doing bulk renames and deletes with a dry run and an undo.

- **Deterministic checks.** Eight Python scripts (standard library only, offline) parse
  scripts, crontabs, Makefiles and dotfiles and report findings with line numbers, fixes,
  `--json` output and CI exit codes.
- **ShellCheck optional.** `shell_lint.py --shellcheck` merges ShellCheck results when it is
  installed and works fine without it.
- **Safe by default.** Linters are read-only and never execute what they read; file
  operations are dry runs until `--apply`, never overwrite, quarantine instead of delete,
  and write an undo log. Secrets in dotfiles are reported by name, never printed.
- **Tested.** 300+ tests with fixture scripts, crontabs, Makefiles, justfiles and dotfiles;
  generated scripts are executed under bash and sh in the test suite (Python 3.11-3.13 in CI).

## Skills

| Skill | What it does | Try asking |
| --- | --- | --- |
| [shell-script-lint](skills/shell-script-lint/SKILL.md) | Safety lint: missing `set -euo pipefail`, unquoted variables, `rm -rf $VAR`, unchecked `cd`, backticks, `curl \| sh`, `eval`, parsing `ls`, `read` without `-r`, fixed `/tmp` names, `chmod 777`, mktemp without trap, `sudo cmd > /etc/file`; optional ShellCheck | "Review deploy.sh before I run it on the server" |
| [posix-sh-portability](skills/posix-sh-portability/SKILL.md) | Bashisms in `#!/bin/sh` (`[[`, arrays, `function`, `==`, `<<<`, `&>`, `source`, `${x//a/b}`, `echo -e`, `read -p`...) and GNU-only flags (`sed -i`, `date -d`, `grep -P`, `readlink -f`, `stat -c`), each with a portable rewrite | "This works on my Mac but fails in the Alpine container with `[[: not found`" |
| [bash-script-template](skills/bash-script-template/SKILL.md) | Generates bash or POSIX sh skeletons: strict mode, `--help`, long/short options, required args, logging, `--dry-run`, EXIT/ERR traps, temp dir cleanup, flock locking | "Write a script that syncs ~/Pictures to the NAS with --dry-run and --delete" |
| [cron-safe-scripts](skills/cron-safe-scripts/SKILL.md) | Crontab checker with next run times: unescaped `%`, overlapping runs, cron's PATH, relative paths, output sent to `/dev/null`, bash under `/bin/sh`, schedules that never run; POSIX `cron-wrapper.sh` with lock, log and timeout; systemd timers | "My backup cron job runs fine by hand but never in cron" |
| [text-processing-recipes](skills/text-processing-recipes/SKILL.md) | Previews a file's fields, delimiter, CRLF/BOM and quoted commas, then suggests awk/cut/jq; cheat sheets for awk, sed (GNU and BSD), jq, CSV and pipelines | "Sum the bytes per IP for 5xx responses in access.log" |
| [dotfiles-review](skills/dotfiles-review/SKILL.md) | Audits `.bashrc`/`.zshrc`/`.profile`: literal tokens, `.` in PATH, `curl \| sh`, output that breaks scp, `set -e`, slow init, `alias rm='rm -rf'`, writable rc files; explains which file loads when | "Why does my terminal take 2 seconds to open?" |
| [task-runner-review](skills/task-runner-review/SKILL.md) | Makefile and justfile lint: spaces instead of tabs, `.PHONY`, lone `cd`, `$VAR` vs `$$VAR`, bash under `/bin/sh`, `rm -rf $(DIR)`, destructive default goal; safe starters with `make help` | "make test says 'Nothing to be done' even though the tests changed" |
| [safe-file-operations](skills/safe-file-operations/SKILL.md) | Dry-run-first regex rename with collision detection, prune old files to quarantine, timestamped backups, undo logs; refuses `/` and `$HOME`; safe rm/find/rsync/sed -i patterns | "Delete all logs older than 30 days under /var/log/myapp" |

## Install

### Claude Code: plugin marketplace (recommended)

```text
/plugin marketplace add saizul/bash-shell-skills
/plugin install bash-shell-skills@bash-shell-skills
```

Or from your shell:

```bash
claude plugin marketplace add saizul/bash-shell-skills
claude plugin install bash-shell-skills@bash-shell-skills
```

Plugin skills are namespaced, e.g. `/bash-shell-skills:shell-script-lint`. Claude also
picks them up automatically when your request matches a skill's description. Update later
with `/plugin marketplace update bash-shell-skills`.

### Claude Code: copy the skills

```bash
git clone https://github.com/saizul/bash-shell-skills.git
# all projects (personal skills)
mkdir -p ~/.claude/skills && cp -r bash-shell-skills/skills/* ~/.claude/skills/
# or just one project
mkdir -p .claude/skills && cp -r bash-shell-skills/skills/shell-script-lint .claude/skills/
```

Each release also has one zip per skill and an all-skills zip under
[Releases](https://github.com/saizul/bash-shell-skills/releases).

### Codex CLI

Codex reads skills from `~/.agents/skills` (all repositories) and `.agents/skills` in a
repository (from the current directory up to the repository root):

```bash
git clone https://github.com/saizul/bash-shell-skills.git
mkdir -p ~/.agents/skills && cp -r bash-shell-skills/skills/* ~/.agents/skills/
# or per repository
mkdir -p .agents/skills && cp -r bash-shell-skills/skills/shell-script-lint .agents/skills/
```

Codex also ships a `$skill-installer` skill that can install skills from a GitHub
repository; ask it to install from `saizul/bash-shell-skills`. Skill locations and the
installer are described in the [Codex skills documentation](https://developers.openai.com/codex/skills);
check it if your Codex version behaves differently. [AGENTS.md](AGENTS.md) explains how
Codex and other agents should use these skills.

### Any other agent

The skills follow the open [Agent Skills format](https://agentskills.io/specification):
a folder with `SKILL.md` (YAML frontmatter + instructions), `scripts/`, `references/` and
`assets/`. Point your agent at the folder, or run the scripts yourself; every script has `--help`.

## Usage examples

```text
> Review scripts/deploy.sh, it runs as root on the web server.
  (Runs shell_lint.py: rm -rf $TARGET/* with no guard, curl | sudo bash, cd without a
   check, no set -e. Returns a diff with "${TARGET:?}", a pinned checksum download and
   strict mode, and lists the lines whose behaviour changes.)

> Our entrypoint.sh fails in the Alpine image: "sh: [[: not found".
  (check_portability.py lists [[ ]], an array and echo -e; rewrites them for BusyBox sh
   and gives you `docker run --rm -v "$PWD:/w" -w /w alpine sh entrypoint.sh --help`.)

> crontab -l attached. The nightly backup never shows up.
  (cron_check.py: `date +%F` with an unescaped %, so cron cut the command short;
   MAILTO="" hid the error. Fixed line with \%F, a log redirect and the next 3 run times.)
```

Run the scripts directly too:

```bash
python3 skills/shell-script-lint/scripts/shell_lint.py bin/ --fail-on medium
python3 skills/shell-script-lint/scripts/shell_lint.py deploy.sh --shellcheck --json
python3 skills/posix-sh-portability/scripts/check_portability.py entrypoint.sh
python3 skills/bash-script-template/scripts/new_script.py --name backup --arg src --arg dest --lock -o backup.sh
crontab -l | python3 skills/cron-safe-scripts/scripts/cron_check.py - --next 5
python3 skills/text-processing-recipes/scripts/field_preview.py export.csv
python3 skills/dotfiles-review/scripts/dotfiles_audit.py --home ~
python3 skills/task-runner-review/scripts/taskfile_lint.py .
python3 skills/safe-file-operations/scripts/safe_ops.py prune ./logs --older-than 30 --glob '*.log'
```

## How skills work

At startup the agent loads only each skill's `name` and `description` (about 100 tokens
each). When your request matches a description, it reads that skill's `SKILL.md`: the
workflow, decision points and safety rules. Longer material lives in `references/` and is
read only when a step needs it; `assets/` holds files to copy (a cron wrapper, Makefile
and justfile starters). Scripts run as normal commands, so their output is exact and repeatable.

```
skills/<skill-name>/
  SKILL.md          frontmatter (name, description) + workflow
  scripts/          standalone Python 3 helpers (stdlib only, --help, --json)
  references/       checks, cheat sheets, background
  assets/           files to copy into your project
```

## FAQ

**Do I need ShellCheck?**
No. `shell-script-lint` has its own checks focused on dangerous patterns. If ShellCheck is
installed, `--shellcheck` adds its findings; if not, the script says so and continues.

**Do the scripts run my shell scripts, crontabs or Makefiles?**
No. They read files and parse them. Only `bash-script-template` writes a file (where you
tell it to, never overwriting), and `safe-file-operations` changes files only with `--apply`.

**Bash or POSIX sh?**
Both. Pick bash when it is guaranteed to exist and you want arrays and `[[ ]]`; pick POSIX
sh for containers, embedded systems and installers. `posix-sh-portability` tells you what
breaks, and `bash-script-template --posix` generates sh skeletons.

**macOS?**
Yes. The checks know macOS's bash 3.2, BSD `sed`/`date`/`stat` and the missing `flock`;
generated scripts and the cron wrapper fall back to mkdir locks there.

**Can I use the linters in CI?**
Yes: every checker exits 1 when findings reach `--fail-on` and supports `--json`.

## Roadmap

Ideas for new skills (great first contributions; see [CONTRIBUTING.md](CONTRIBUTING.md)):

- `ssh-config-review` - `~/.ssh/config` and `authorized_keys` hygiene, agent forwarding, key types
- `shell-testing-bats` - test shell scripts with bats-core or shunit2, fixtures and mocks for commands
- `systemd-unit-review` - lint service and timer units: restart policies, hardening, environment files
- `log-rotation` - logrotate rules, `copytruncate` vs `create`, journald limits
- `shell-completion` - write bash/zsh completion scripts for your CLI
- `shell-to-python` - decide when a script should become Python and port it step by step
- `docker-entrypoint-scripts` - signals, `exec "$@"`, PID 1, env templating in entrypoints
- `command-line-json-yaml` - yq and jq recipes for editing config files safely

## Contributing

Contributions are welcome: new checks, false-positive fixes, fixtures from real scripts
(redacted), new skills and better docs. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the
skill template, the quality bar and how to run the validator and tests:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python tools/validate_skills.py && ruff check . && ruff format --check . && pytest
```

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) and report security issues
privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) (c) Saizul Amin
