# Adding strict mode to an existing script

`set -euo pipefail` is the right default for new bash scripts, but adding it to an old
script changes behaviour. Walk through these before you propose it.

## What each option does

| Option | Effect | Typical breakage |
| --- | --- | --- |
| `-e` (errexit) | exit when a simple command fails | `grep` with no match (exit 1), `diff` with differences, `((count++))` when count is 0 |
| `-u` (nounset) | error on unset variables | optional env vars (`$DEBUG`), `$1` when no argument was given, empty arrays in bash < 4.4 |
| `-o pipefail` | a pipeline fails if any stage fails | `cmd \| head -1` (SIGPIPE, exit 141), `grep x file \| wc -l` with no match |
| `-E` (errtrace, bash) | ERR trap also fires in functions and subshells | none, needed for `trap ... ERR` to be useful |

## Patterns that keep working under strict mode

```bash
grep -q pattern file || true                 # "no match" is fine here
if grep -q pattern file; then ...; fi        # conditions never trigger -e
count=$((count + 1))                         # instead of ((count++))
: "${DEBUG:=0}"                               # default for optional variables
name=${1:-}                                  # optional argument
first=$(some_cmd | head -n1) || true         # accept SIGPIPE from head
cmd ${arr[@]+"${arr[@]}"}                    # empty array, bash < 4.4 with -u
```

## Where set -e does NOT stop the script

- Commands in `if`, `while`, `until` conditions and anything left of `&&` / `||`.
- Every command inside a function that is itself called in such a condition
  (`if deploy; then` disables -e inside `deploy`).
- Command substitution in bash before 4.4 unless `shopt -s inherit_errexit`.
- `local x=$(cmd)` and `export x=$(cmd)`: the status is that of `local`/`export`.

So strict mode is a safety net, not error handling. Check the important commands
explicitly: `cp -- "$src" "$dst" || die "copy failed"`.

## sh (dash, BusyBox)

Use `set -eu`. `pipefail` is in POSIX.1-2024 and in recent dash/BusyBox, but older
versions reject it with "Illegal option -o pipefail", which aborts the script. If you
need it on old systems, test for it: `(set -o pipefail) 2>/dev/null && set -o pipefail`.

## Proposing the change

1. List each line that will now stop the script and say what you did about it.
2. Prefer adding strict mode plus explicit `|| true` over leaving it out.
3. Suggest a dry run (`--dry-run`, or running on a copy of the data) before the first real run.
