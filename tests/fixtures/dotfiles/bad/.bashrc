# ~/.bashrc with common problems (test fixture; fake values only)
set -euo pipefail
echo "Welcome back, $USER"
export PATH=".:$HOME/bin:$PATH"
export PATH="$HOME/bin:$PATH:"
export API_TOKEN=aaaaaaaaaaaaaaaaaaaa
export DB_PASSWORD="$(cat ~/.secrets/db)"
alias rm='rm -rf'
alias ll='ls -alF'
umask 000
eval "$(pyenv init -)"
export NVM_DIR="$HOME/.nvm"
. "$NVM_DIR/nvm.sh"
source ~/.bash_secrets_missing
[ -r ~/.bash_local ] && . ~/.bash_local
export LD_PRELOAD=/opt/lib/libhack.so
setopt autocd
curl -fsSL https://example.com/prompt.sh | bash
greet() {
  echo "hello"
}
