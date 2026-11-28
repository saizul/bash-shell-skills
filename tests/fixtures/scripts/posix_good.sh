#!/bin/sh
# Portable POSIX sh (test fixture)
set -eu
name=${1:-world}
count=${2:-1}
if [ -n "$name" ] && [ "$name" = "world" ]; then
  printf 'hello %s\n' "$name"
fi
greet() {
  printf 'hi %s\n' "$1"
}
if [ -r ./lib.sh ]; then
  # shellcheck source=/dev/null
  . ./lib.sh
fi
upper=$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')
i=0
while [ "$i" -lt 3 ]; do i=$((i + 1)); done
find . -name '*.txt' -exec printf '%s\n' {} +
echo 'arrays like (a b) and [[ ]] inside quotes are fine'
cat <<'EOF2'
[[ heredoc text is not code ]] ${x//a/b} function x
EOF2
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT INT TERM
printf '%s\n' "$count" > "$tmp"
sed 's/a/b/' file.txt > file.txt.new && mv file.txt.new file.txt
command -v git >/dev/null 2>&1 || exit 1
greet "$upper"
