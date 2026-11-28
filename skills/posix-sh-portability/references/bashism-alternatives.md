# Bashisms and their POSIX sh rewrites

Every rewrite below runs in dash, BusyBox ash and `bash --posix`.

| Id | Bash | POSIX sh |
| --- | --- | --- |
| PX001 | `[[ -n $x ]]` | `[ -n "$x" ]` |
| PX001 | `[[ $a == b* ]]` | `case $a in b*) ...;; esac` |
| PX001 | `[[ $s =~ ^[0-9]+$ ]]` | `case $s in ''\|*[!0-9]*) no;; *) yes;; esac` or `printf '%s\n' "$s" \| grep -Eq '^[0-9]+$'` |
| PX001 | `[[ -f a && -r a ]]` | `[ -f a ] && [ -r a ]` |
| PX002 | `[ "$a" == "$b" ]` | `[ "$a" = "$b" ]` |
| PX003 | `function f { ...; }` | `f() { ...; }` |
| PX004 | `arr=(a b c); "${arr[@]}"` | `set -- a b c; "$@"` (save first args with `for a do ... done` if needed) |
| PX004 | `${#arr[@]}` | `$#` after `set --` |
| PX004 | `mapfile -t lines < f` | `while IFS= read -r line; do ...; done < f` |
| PX005 | `tab=$'\t'` | `tab=$(printf '\t')` (newline: `nl='\n'` does not work; use a literal newline in quotes) |
| PX006 | `cmd <<< "$s"` | `printf '%s\n' "$s" \| cmd` |
| PX007 | `cmd &> log` | `cmd > log 2>&1` |
| PX007 | `cmd \|& tee log` | `cmd 2>&1 \| tee log` |
| PX008 | `source lib.sh` | `. ./lib.sh` (a path is required: `.` searches PATH, not the current directory) |
| PX009 | `let i++`, `((i++))` | `i=$((i + 1))` |
| PX009 | `(( x > 3 ))` | `[ "$x" -gt 3 ]` |
| PX010 | `diff <(sort a) <(sort b)` | `sort a > "$t1"; sort b > "$t2"; diff "$t1" "$t2"` with `mktemp` and a trap |
| PX010 | `while read l; do n=$((n+1)); done < <(cmd)` | `cmd > "$tmp"; while ... done < "$tmp"` (a pipe would run the loop in a subshell and lose `n`) |
| PX011 | `mkdir {a,b,c}` | `mkdir a b c` |
| PX011 | `for i in {1..10}` | `i=1; while [ "$i" -le 10 ]; do ...; i=$((i + 1)); done` |
| PX012 | `${var:0:3}` | `printf '%.3s' "$var"` or `$(printf '%s' "$var" \| cut -c1-3)` |
| PX012 | `${var//a/b}` | `$(printf '%s' "$var" \| sed 's/a/b/g')` |
| PX012 | `${var^^}` / `${var,,}` | `$(printf '%s' "$var" \| tr '[:lower:]' '[:upper:]')` |
| PX012 | `${!name}` | `eval "value=\${$name}"` only for trusted names; better: restructure |
| PX013 | `$RANDOM` | `awk 'BEGIN { srand(); print int(rand() * 32768) }'` |
| PX013 | `$EUID` / `$UID` | `$(id -u)` |
| PX013 | `$HOSTNAME` | `$(hostname)` or `$(uname -n)` |
| PX013 | `${BASH_SOURCE[0]}` | `$0` (not reliable when sourced; pass the path in) |
| PX013 | `$SECONDS` | `start=$(date +%s)` ... `$(( $(date +%s) - start ))` |
| PX014 | `echo -e "a\tb"` | `printf 'a\tb\n'` |
| PX014 | `echo -n "x"` | `printf '%s' "x"` |
| PX015 | `read -p "Name: " n` | `printf 'Name: ' >&2; read -r n` |
| PX015 | `read -s pw` | `stty -echo; read -r pw; stty echo; printf '\n'` (restore in a trap) |
| PX015 | `read -t 5 x` | no portable timeout; avoid prompting in scripts that must not hang |
| PX016 | `local x` | supported by dash/ash/BusyBox/bash; for ksh93 or strict POSIX use unique names |
| PX017 | `pushd dir; ...; popd` | `(cd dir && ...)` |
| PX017 | `declare -r X=1` | `readonly X=1` |
| PX017 | `shopt -s nullglob` | `for f in ./*.txt; do [ -e "$f" ] \|\| continue; ...` |
| PX018 | `trap 'cleanup' ERR` | `set -e` plus `trap 'cleanup' EXIT` (EXIT runs on errors too) |
| PX019 | `set -o pipefail` | POSIX.1-2024 and recent dash/BusyBox have it; for old systems: `(set -o pipefail) 2>/dev/null && set -o pipefail` |
| PX020 | `printf -v out '%05d' "$n"` | `out=$(printf '%05d' "$n")` |
| PX021 | `$(< file)` | `$(cat file)` |
| PX022 | `s+=x` | `s="${s}x"` |
| PX023 | `which git` | `command -v git` |
| PX024 | `$[ 1 + 2 ]` | `$(( 1 + 2 ))` |

## Things that are POSIX (no need to change)

`$(( ))`, `${var:-default}`, `${var:=default}`, `${var:?msg}`, `${var:+alt}`, `${#var}`,
`${var#prefix}`, `${var##prefix}`, `${var%suffix}`, `${var%%suffix}`, `$(cmd)`, `getopts`,
`command -v`, `printf`, `case`, `trap ... EXIT INT TERM`, `[ -e ]`, `test`, `read -r`,
`set -eu`, `umask`, `wait`, `kill -s TERM`, `. file`.

## Quick test matrix

```bash
for sh in dash "busybox sh" "bash --posix" "zsh --emulate sh"; do
  echo "== $sh"; $sh -n script.sh && $sh script.sh --help >/dev/null && echo ok
done
```
