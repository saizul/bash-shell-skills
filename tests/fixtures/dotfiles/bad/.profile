# read by /bin/sh at login (test fixture)
export PATH=/opt/tools/bin
if [[ -d "$HOME/.cargo" ]]; then source "$HOME/.cargo/env"; fi
