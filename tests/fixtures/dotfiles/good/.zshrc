# ~/.zshrc (test fixture)
setopt hist_ignore_space
autoload -Uz compinit && compinit -C
typeset -U path
path=("$HOME/.local/bin" $path)
