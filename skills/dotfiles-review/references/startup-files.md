# Which startup file runs when

## bash

| Shell type | Reads |
| --- | --- |
| login (ssh login, `bash -l`, macOS Terminal.app and iTerm2 by default, Linux console) | `/etc/profile`, then the FIRST of `~/.bash_profile`, `~/.bash_login`, `~/.profile` |
| interactive non-login (new terminal tab on most Linux desktops, `bash` typed in a shell) | `/etc/bash.bashrc` (Debian/Ubuntu), `~/.bashrc` |
| non-interactive (`bash script.sh`, `bash -c`) | the file named in `$BASH_ENV`, nothing else |
| `ssh host cmd` | `~/.bashrc` as well on most Linux builds (bash detects sshd), so it must be silent for non-interactive use |
| invoked as `sh` | login: `/etc/profile`, `~/.profile`; interactive: the file in `$ENV` |

Consequences:

- Put everything in `~/.bashrc` and make `~/.bash_profile` source it:
  ```bash
  # ~/.bash_profile
  [ -r ~/.profile ] && . ~/.profile      # optional: shared POSIX settings
  [ -r ~/.bashrc ] && . ~/.bashrc
  ```
- Start `~/.bashrc` with an interactive guard, so `scp`, `rsync` and `ssh host cmd` get no
  output and no slow init:
  ```bash
  case $- in *i*) ;; *) return ;; esac
  ```
- `~/.profile` is also read by `/bin/sh` (dash) and display managers: keep it POSIX.

## zsh

Order for each shell type (system files in `/etc/zsh/` or `/etc/` first):

| File | login | interactive | scripts (`zsh x.zsh`) |
| --- | --- | --- | --- |
| `~/.zshenv` | yes | yes | **yes** |
| `~/.zprofile` | yes | | |
| `~/.zshrc` | | yes | |
| `~/.zlogin` | yes | | |
| `~/.zlogout` | on exit | | |

- `.zshenv` runs for every zsh, including scripts and `ssh host cmd`: only environment
  variables there, never output, never slow commands.
- Aliases, prompt, completion, key bindings: `.zshrc`.
- On macOS, `/etc/zprofile` runs `path_helper`, which reorders PATH after `.zshenv`.
  Set PATH in `.zprofile` or `.zshrc`, not `.zshenv`, or your order is lost.
- macOS Terminal opens login shells: `.zprofile` and `.zshrc` both run.

## Other environments

- **VS Code / IDE terminals** usually start a login or interactive shell like the OS
  terminal; tasks and debuggers may start non-interactive shells (no `.bashrc`).
- **tmux** starts login shells by default (`default-command` empty): `.bash_profile` or
  `.zprofile` run in each pane.
- **cron, systemd, launchd** read none of these files.
- **sudo** resets the environment (`env_reset`); `sudo -i` runs root's login files.
- **GUI apps on macOS** do not see variables from shell files; use `launchctl setenv` or
  the app's own config.

## Fast startup patterns

Cache tool init output instead of running it every time:

```bash
# zsh / bash: regenerate when the tool binary changes
cache=~/.cache/pyenv-init.sh
if [[ ! -s $cache || $(command -v pyenv) -nt $cache ]]; then
  mkdir -p ~/.cache && pyenv init - > "$cache"
fi
source "$cache"
```

Lazy-load nvm (defines node/npm/npx only when first used):

```bash
export NVM_DIR="$HOME/.nvm"
nvm() { unset -f nvm node npm npx; . "$NVM_DIR/nvm.sh"; nvm "$@"; }
node() { nvm >/dev/null; node "$@"; }
npm()  { nvm >/dev/null; npm "$@"; }
npx()  { nvm >/dev/null; npx "$@"; }
```

zsh completion: run `compinit` once, with a daily security check only:

```zsh
setopt extendedglob   # needed for the (#q...) glob qualifier
autoload -Uz compinit
if [[ -n ${ZDOTDIR:-$HOME}/.zcompdump(#qN.mh+24) ]]; then compinit; else compinit -C; fi
```

Homebrew: replace `$(brew --prefix)` with the literal prefix (`/opt/homebrew` on Apple
silicon, `/usr/local` on Intel), or cache `brew shellenv` like the pyenv example.

## PATH hygiene

```bash
path_prepend() { case ":$PATH:" in *":$1:"*) ;; *) PATH="$1:$PATH" ;; esac; }
path_prepend "$HOME/.local/bin"
export PATH
```

zsh: `typeset -U path` removes duplicates automatically; then `path=(~/.local/bin $path)`.

Never put `.` or an empty element (`::`, a leading or trailing `:`) in PATH: running `ls`
inside a downloaded folder could run `./ls`.

## Secrets

Load at runtime instead of storing:

| Platform | Command |
| --- | --- |
| macOS Keychain | `security find-generic-password -w -s NAME` (store: `security add-generic-password -s NAME -a "$USER" -w`) |
| Linux (libsecret) | `secret-tool lookup service NAME` |
| pass | `pass show NAME` |
| 1Password CLI | `op read op://vault/item/field` |
| file | `export TOKEN="$(cat ~/.config/tool/token)"` with `chmod 600`, outside git |

Loading at every shell start can prompt or be slow; prefer a function that loads the
secret only for the command that needs it: `gh() { GH_TOKEN="$(pass show gh)" command gh "$@"; }`.

Before publishing a dotfiles repository: audit it, scan its history (`gitleaks detect`),
and rotate anything that was ever committed.
