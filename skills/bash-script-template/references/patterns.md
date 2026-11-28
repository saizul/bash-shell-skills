# Patterns for the body of a script

All snippets assume the generated skeleton (`run`, `info`, `warn`, `die`, `$TMP_DIR`,
`$DRY_RUN`). Bash unless marked sh.

## Optional arguments with arrays (bash)

```bash
rsync_args=(-a --human-readable)
[[ -n $EXCLUDE ]] && rsync_args+=(--exclude "$EXCLUDE")
(( DELETE )) && rsync_args+=(--delete)
run rsync "${rsync_args[@]}" -- "$SRC/" "$DEST/"
```

POSIX sh has no arrays; use `set --`:

```sh
set -- -a
[ -n "$EXCLUDE" ] && set -- "$@" --exclude "$EXCLUDE"
run rsync "$@" -- "$SRC/" "$DEST/"
```

## Validate early

```bash
[[ -d $SRC ]] || die "source is not a directory: $SRC"
[[ -w $DEST ]] || die "cannot write to $DEST"
command -v rsync >/dev/null 2>&1 || die "rsync is required (apt install rsync / brew install rsync)"
[[ $COUNT =~ ^[0-9]+$ ]] || die "--count must be a number"
```

## Confirm destructive steps

```bash
confirm() {
  (( ASSUME_YES )) && return 0
  [[ -t 0 ]] || die "refusing to $1 without --yes (stdin is not a terminal)"
  local reply
  read -r -p "$1? [y/N] " reply
  [[ $reply == [yY] || $reply == [yY][eE][sS] ]]
}
confirm "delete $n files in $DEST" || { info "aborted"; exit 1; }
```

Add `--flag yes` when generating, and map it: `ASSUME_YES=$YES`.

## Retries with backoff

```bash
retry() {
  local attempts=$1 delay=$2; shift 2
  local i
  for (( i = 1; i <= attempts; i++ )); do
    "$@" && return 0
    warn "attempt $i/$attempts failed: $*"
    (( i < attempts )) && sleep "$delay" && delay=$(( delay * 2 ))
  done
  return 1
}
retry 5 2 curl -fsS -o "$TMP_DIR/data.json" "$URL" || die "download failed"
```

## Colours only on a terminal

```bash
if [[ -t 2 && -z ${NO_COLOR:-} ]]; then red=$'\e[31m'; reset=$'\e[0m'; else red=''; reset=''; fi
warn() { _log WARN "${red}$*${reset}"; }
```

Respect `NO_COLOR` (https://no-color.org).

## Reading files and command output safely

```bash
while IFS= read -r line || [[ -n $line ]]; do     # keeps spaces, backslashes and a last line without \n
  ...
done < "$file"

while IFS= read -r -d '' f; do                    # file names with spaces/newlines
  ...
done < <(find "$SRC" -type f -name '*.jpg' -print0)
```

## Atomic writes

Write to a temp file in the same directory, then `mv` (rename is atomic on one filesystem):

```bash
tmp=$(mktemp "${target}.XXXXXX")
generate > "$tmp"
chmod 644 "$tmp"
mv -f -- "$tmp" "$target"
```

## Secrets

- Read them from the environment or a file (`--token-file`), never from a positional
  argument: arguments are visible in `ps` and shell history.
- Do not `set -x` in a script that handles secrets; if you need tracing, unset it around them.
- `debug "+ $*"` in `run` logs arguments; do not pass secrets as arguments to `run`.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | runtime failure (`die`) |
| 2 | usage error (bad option, missing argument) |
| 130 / 143 | interrupted (Ctrl-C) / terminated |

## Script directory and sourcing

`SCRIPT_DIR` (bash skeleton) resolves the real directory, so `"$SCRIPT_DIR/lib.sh"` works
from any working directory. If a script can also be sourced, guard `main`:

```bash
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; fi
```

## Locking (--lock)

`flock -n 9` on Linux holds the lock until the process exits, even after `kill -9`.
macOS has no `flock(1)`; the skeleton falls back to `mkdir LOCK.d`, which is atomic but
leaves a stale directory after `kill -9`. Remove it by hand after checking no copy runs
(`pgrep -f script-name`).
