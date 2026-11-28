---
name: dotfiles-review
description: Review shell startup files (.bashrc, .bash_profile, .profile, .zshrc, .zshenv, .zprofile, aliases) with a read-only audit script - literal API tokens and passwords (values never printed), '.' or empty entries in PATH, PATH replaced without $PATH, duplicate PATH entries, curl | sh at startup, output that breaks scp/rsync/sftp, set -e that closes the terminal, slow init lines (pyenv/rbenv/nvm/conda/brew --prefix/compinit), sourcing missing files, alias rm='rm -rf', umask 000, LD_PRELOAD exports, group/world-writable rc files, bash/zsh syntax in .profile, .bash_profile not loading .bashrc. Explains which file loads when (login vs interactive, bash vs zsh, macOS vs Linux). Use when the user shares dotfiles, asks why the shell is slow to start, why an alias or PATH change "doesn't work", why scp/rsync fails with protocol errors, or wants their shell config cleaned up or made safe to publish.
license: MIT
compatibility: Python 3.8+ standard library only. Reads files; never sources or executes them.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Dotfiles review

Shell startup files run on every new terminal, every `ssh host cmd` and often every
`scp`. Mistakes there leak secrets, slow down every shell, or break file transfers.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Review my .zshrc / .bashrc", "clean up my dotfiles", "can I publish my dotfiles repo?"
- "My terminal takes 2 seconds to open"
- "My alias / PATH change works in one terminal but not another", "not in VS Code / tmux / ssh"
- `scp`/`rsync`/`sftp` fail with "protocol error" or "message too long"
- A command runs the wrong version (PATH order) or "command not found" only in some shells

## When not to use

- Scripts (files you run, not source): `shell-script-lint`
- Cron jobs that rely on your shell config: `cron-safe-scripts` (cron does not read dotfiles)
- Git, SSH or editor config files: outside this skill

## Workflow

1. **Read-only audit.** Do not `source` the files or start a shell with them.
   ```bash
   python3 scripts/dotfiles_audit.py ~/.bashrc ~/.zshrc
   python3 scripts/dotfiles_audit.py --home ~                 # all known startup files in ~
   python3 scripts/dotfiles_audit.py --home ./dotfiles --json # a dotfiles repo checkout
   ```
   Secret values are never printed, only the variable name, line and length. Exit 1 =
   findings at or above `--fail-on` (default `medium`). `--no-perms` skips the
   permission check (useful on a git checkout).
2. **Triage:**
   1. `DF001` literal secrets, `DF011` passwords piped to sudo: tell the user to **rotate**
      the credential now (it is in backups, history and maybe a public dotfiles repo),
      then load it at runtime (keychain, `pass`, `op`, `secret-tool`, or a `chmod 600` file
      that is not in git).
   2. `DF002` `.`/empty PATH entries, `DF012` writable rc files, `DF004` curl | sh,
      `DF013` LD_PRELOAD: code execution risks.
   3. `DF005` output in non-interactive files, `DF006` set -e/-u, `DF017` PATH replaced:
      breakage.
   4. `DF014` wrong-shell syntax, `DF015` .bash_profile without .bashrc, `DF008` missing
      sourced files, `DF009` dangerous aliases, `DF010` umask.
   5. `DF007` slow startup lines and `DF003` duplicate PATH entries.
3. **Explain which file is read when** if the problem is "works here, not there":
   [references/startup-files.md](references/startup-files.md) has the load order for bash
   and zsh, login vs interactive, macOS Terminal vs Linux, ssh, tmux and IDE terminals.
4. **Measure startup** when speed is the question (the user runs these; they start a shell):
   ```bash
   for i in 1 2 3 4 5; do /usr/bin/time zsh -i -c exit; done       # or bash -i -c exit
   zsh -i -c 'zmodload zsh/zprof; source ~/.zshrc; zprof' | head -20
   bash -x -i -c exit 2>&1 | ts -i '%.s' | sort -rn | head          # ts is in moreutils
   ```
   Then apply the lazy-loading and caching patterns in the reference.
5. **Propose edits as a diff**, grouped by file, with the reason per change. Keep the
   user's style and order. Do not rewrite the whole file, and do not edit the files
   yourself unless asked; suggest `cp ~/.zshrc ~/.zshrc.bak` first.
6. **Verify:** re-run the audit; for output problems test `ssh localhost true` or
   `bash -c 'echo ok'` prints only `ok`; open a new terminal to check that nothing errors.

## Output

```
Reviewed ~/.bashrc (bash), ~/.bash_profile (bash), ~/.zshrc (zsh): 2 high, 3 medium, 4 info

HIGH  .bashrc:6   OPENAI_API_KEY is a literal (51 chars) -> rotate it, then:
                  export OPENAI_API_KEY="$(security find-generic-password -w -s openai)"
HIGH  .bashrc:4   PATH starts with '.' -> remove it
MED   .bashrc:3   echo "Welcome" before the interactive guard breaks scp -> move below line 9
INFO  .zshrc:11   eval "$(pyenv init -)" -> cache it (saves ~150 ms per shell)

Diff below. Startup: 820 ms -> ~260 ms (measured with zsh -i -c exit, 5 runs).
```
