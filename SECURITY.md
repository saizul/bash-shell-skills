# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## What counts as a vulnerability

These skills are run by AI agents on real machines and servers, so unsafe guidance is
treated like a code vulnerability:

- A checker that executes, sources or evaluates the script, crontab, Makefile or dotfile
  it reads (command injection through crafted input)
- A script that prints a secret value found in dotfiles or scripts instead of only its name
  and location
- `safe_ops.py` changing, overwriting or deleting files without `--apply`, deleting
  without `--delete`, escaping the given root, or following symlinks out of it
- `new_script.py` overwriting an existing file without `--force`, or generating scripts
  with injection bugs (unquoted expansions, `eval` of user input)
- Network calls from any script
- A `SKILL.md` workflow or reference that tells the agent to delete data, install a
  crontab, change system settings or run downloaded code without asking the user first
- Advice that is wrong in a way that loses data, e.g. a "safe" `rm` or `rsync --delete`
  pattern that can delete outside the intended folder

A check that misses a problem (false negative) is a normal bug: please open an issue.

## Reporting

Please **do not** open a public issue. Use
[GitHub private vulnerability reporting](https://github.com/saizul/bash-shell-skills/security/advisories/new)
with the affected skill, version, impact and steps to reproduce. Remove real secrets,
hostnames and personal paths from examples.

You will get an answer within 5 working days. Fixes are released as soon as possible and
credited in the changelog unless you prefer otherwise.

Vulnerabilities in bash, ShellCheck, cron, make or just themselves should go to those projects.
