# Contributing to bash-shell-skills

Thank you for helping! New checks, false-positive fixes, fixtures from real scripts
(redacted), new skills and clearer docs are all welcome.

- [Ways to contribute](#ways-to-contribute)
- [Good first issues](#good-first-issues)
- [Development setup](#development-setup)
- [Repository layout](#repository-layout)
- [Write a new skill](#write-a-new-skill)
- [Quality bar](#quality-bar)
- [Pull request process](#pull-request-process)

## Ways to contribute

| Size | Idea |
| --- | --- |
| 10 minutes | Fix a typo, add an awk/sed/jq recipe you use, clarify a workflow step |
| 30 minutes | Add a fixture that shows a false positive or a missed finding |
| 1-2 hours | Add a check to an existing script (see below) |
| Half a day | Write a new skill from the template |

Comment on an issue before you start so nobody else picks the same one.

## Good first issues

Each of these is self-contained and touches one script and its test file.

1. **shell-script-lint: `SH018` unquoted `$(...)`.** Report `rm $(cat list)` and
   `cp $(find ...) dest` (word splitting of command output), but not assignments.
2. **shell-script-lint: `SH019` `sudo echo x > /root/file`.** The redirect runs as the
   normal user; suggest `echo x | sudo tee /root/file >/dev/null`.
3. **shell-script-lint: `--baseline FILE`.** Accept a JSON file of accepted findings
   (file + id + line text) and report only new ones, for gradual adoption in CI.
4. **posix-sh-portability: `test -a` / `-o`.** Flag `[ a -a b ]` and `[ a -o b ]`
   (obsolescent in POSIX) and suggest `[ a ] && [ b ]`.
5. **posix-sh-portability: `echo` with backslashes.** Flag `echo "a\tb"` in sh scripts
   (dash interprets escapes, bash does not) and suggest `printf`.
6. **cron-safe-scripts: `@reboot` on systems without it.** Add `--busybox` mode that also
   reports BusyBox crond limitations (no `@reboot`, no `CRON_TZ`).
7. **cron-safe-scripts: same-minute pile-up.** Report when more than N jobs start at
   `0 * * * *` / `0 0 * * *` and suggest spreading them.
8. **dotfiles-review: `HISTCONTROL`.** Report `info` when no `ignorespace`/`ignoreboth`
   is set, so commands typed with a leading space (containing secrets) stay out of history.
9. **dotfiles-review: zsh `path` array duplicates.** Understand `path=(... $path)` and
   `typeset -U path` when counting duplicate PATH entries.
10. **task-runner-review: `MK016` missing `--` before variable paths.** `cp $(SRC) $(DEST)`
    where a value starting with `-` becomes an option.
11. **text-processing-recipes: fixed-width files.** Detect fixed-width columns (all lines
    the same length, spaces aligned) and suggest `cut -c` ranges.
12. **safe-file-operations: `--exclude` glob** for `rename` and `prune`.
13. **New skill: `shell-testing-bats`** (see the roadmap in the README).

## Development setup

```bash
git clone https://github.com/saizul/bash-shell-skills.git
cd bash-shell-skills
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

python tools/validate_skills.py   # SKILL.md frontmatter, sections, links, assets, marketplace listing
ruff check . && ruff format --check .
pytest
```

Optional tools make more tests run (they are skipped otherwise): `shellcheck`, `dash`,
`flock` (util-linux), `make`, `just`. On macOS: `brew install shellcheck dash just`.

To try your changes in Claude Code, either copy a skill to `~/.claude/skills/` or add your
checkout as a local marketplace:

```bash
claude plugin marketplace add ./bash-shell-skills
claude plugin install bash-shell-skills@bash-shell-skills
```

For Codex, copy the skill folder to `~/.agents/skills/`.

## Repository layout

```
.claude-plugin/
  marketplace.json      marketplace + plugin entry listing every skill
  plugin.json           plugin manifest (name, version, author)
skills/<name>/
  SKILL.md              frontmatter + workflow (the part agents read)
  scripts/*.py          standalone helpers, Python 3.8+ stdlib only
  references/*.md       detail loaded on demand
  assets/               files to copy (cron-wrapper.sh, Makefile, justfile)
templates/skill/        copy this to start a new skill
tests/
  test_<skill>.py       one test module per skill
  fixtures/scripts/     shell scripts (good and bad)
  fixtures/cron/        crontabs
  fixtures/dotfiles/    startup files
  fixtures/taskfiles/   Makefiles and justfiles
  fixtures/text/        CSV, TSV, logs, JSON Lines
tools/validate_skills.py
```

## Write a new skill

1. Open a "New skill proposal" issue first so we can agree on scope.
2. Copy the template:
   ```bash
   cp -r templates/skill skills/my-shell-skill
   mv skills/my-shell-skill/scripts/your_script.py skills/my-shell-skill/scripts/my_check.py
   ```
3. Edit `SKILL.md`:
   - `name` equals the folder name: lowercase letters, digits, single hyphens, max 64 chars.
   - `description` (max 1024 chars) says **what** it does with concrete keywords and **when**
     to use it, starting the second part with "Use when ...". This text decides whether
     the agent picks the skill, so list the phrases and error messages users actually type.
   - Required sections: `## When to use`, `## When not to use`, `## Workflow`, `## Output`.
   - Workflow steps are imperative and numbered, with exact commands, decision points and
     the point where the agent must ask before changing anything.
   - Keep it under 400 lines; move tables and long examples to `references/`.
4. Write the script: `argparse` with a useful `--help`, `--json` output, exit codes
   0 (ok) / 1 (findings) / 2 (error), read-only or dry-run by default, no network,
   never execute the input, never print secret values.
5. Add `tests/test_my_shell_skill.py` with fixtures in `tests/fixtures/`. Cover a bad
   input, a clean input with no findings, edge cases (quotes, heredocs, comments) and the
   CLI exit codes. If you claim a shell behaviour, add a test that runs it in `sh`/`bash`
   (skip when the tool is missing).
6. Add the skill to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the README
   skills table, the table in `AGENTS.md`, the bug report dropdown and `CHANGELOG.md`
   under "Unreleased".
7. Run the validator, ruff and pytest.

## Quality bar

- **Correct shell.** Every snippet in a `SKILL.md` or reference must work as written in
  the shells it claims (state "bash only" or "GNU only" when it is). Run it.
- **Safety first.** A skill must never tell the agent to delete, overwrite, install a
  crontab or edit startup files without showing the change and getting confirmation.
- **Deterministic where it matters.** If a step is "scan this file for X", write a
  script and test it instead of relying on the model reading 500 lines of shell.
- **Low false positives.** A noisy check gets ignored. Prefer `low`/`info`, document known
  false positives in the skill's references, and support inline suppression.
- **Fake secrets only.** Build test tokens from pieces in test code so secret scanners do
  not match the repository.

## Pull request process

1. Fork, create a branch, make focused commits.
2. Make sure CI passes locally (validator, ruff, pytest).
3. Fill in the pull request template.
4. A maintainer reviews within a few days. Small, focused pull requests are merged fastest.

By contributing you agree that your contributions are licensed under the MIT License.
