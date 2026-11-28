## What does this pull request do?

<!-- One or two sentences. Link the issue: "Closes #123". -->

## Type

- [ ] New skill
- [ ] New check or option in an existing script
- [ ] Workflow / reference improvement
- [ ] False positive / bug fix
- [ ] Repository tooling (validator, CI)

## Checklist

- [ ] `python tools/validate_skills.py` passes
- [ ] `ruff check . && ruff format --check .` passes
- [ ] `pytest` passes; new script behaviour has tests with fixtures in `tests/fixtures/`
- [ ] Scripts use only the Python standard library (or POSIX sh), support `--help`, have a
      `--json` option where output is structured, and exit non-zero on findings
- [ ] Scripts are read-only or dry-run by default, make no network calls and never print secret values
- [ ] Shell snippets in docs were run on at least one of: dash, bash, BusyBox sh, macOS
- [ ] Fixtures contain no real secrets, personal data or real hostnames (use example.com,
      documentation IPs and fake values that secret scanners do not match)
- [ ] New skills: listed in `.claude-plugin/marketplace.json`, the README skills table,
      `AGENTS.md`, the bug report dropdown and CHANGELOG.md
