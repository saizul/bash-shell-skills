# ~/.bashrc (test fixture)
# shellcheck shell=bash
case $- in
  *i*) ;;
  *) return ;;
esac
echo "interactive only"
path_add() {
  case ":$PATH:" in
    *":$1:"*) ;;
    *) PATH="$1:$PATH" ;;
  esac
}
path_add "$HOME/.local/bin"
export PATH
export GITHUB_TOKEN="$(security find-generic-password -w -s github-token 2>/dev/null)"
alias rm='rm -i'
umask 022
[ -r ~/.bash_aliases ] && . ~/.bash_aliases
HISTCONTROL=ignoreboth
