# shell_lint.py checks

Severity is a default; adjust it to the script's context (a throwaway local helper is not
a production deploy script). ShellCheck codes in brackets are the closest equivalents.

| Id | Severity | What it finds |
| --- | --- | --- |
| SH001 | low | `.sh` file without a shebang |
| SH002 | medium | no `set -e` / `set -o errexit` anywhere |
| SH003 | low/medium | unquoted `$var`, `${var}`, `$1`, `$@` (medium near rm/mv/cp/cd/test) [SC2086] |
| SH004 | high | `rm -r` whose path starts with a variable that is not `${VAR:?}` |
| SH005 | medium | `cd` not followed by `\|\|`/`&&` in a script without errexit [SC2164] |
| SH006 | low | backtick command substitution [SC2006] |
| SH007 | high | `curl`/`wget` piped into `sh`/`bash`, `bash <(curl ...)` |
| SH008 | medium | `eval` |
| SH009 | info | `cat file \| grep ...` [SC2002] |
| SH010 | medium | `$(ls ...)`, `ls \| while/grep/xargs` [SC2045, SC2010] |
| SH011 | low | `read` without `-r` [SC2162] |
| SH012 | medium | fixed `/tmp/name` paths |
| SH013 | medium | `chmod 777`, `a+rwx`, `o+w` |
| SH014 | low | `mktemp` used but no `trap` anywhere |
| SH015 | low | `local x=$(cmd)` / `export x=$(cmd)` hides cmd's exit status [SC2155] |
| SH016 | low | `find ... \| xargs` without `-print0` / `-0` |
| SH017 | low | bash with `set -e`, pipes, but no `pipefail` |
| SH019 | medium | `sudo cmd > file`: the redirect runs as you, not as root |

## Fixes and notes

**SH002 errexit.** Add `set -euo pipefail` (bash) or `set -eu` (sh). See
`strict-mode.md` in this folder for the behaviour changes. Libraries meant to be sourced
(no shebang, not `.sh`) are skipped.

**SH003 quoting.** Quote every expansion unless you want splitting: `"$file"`,
`"${arr[@]}"`, `"$@"`. Not reported: inside `[[ ]]`, right side of assignments
(`x=$y`), `case $x in`, arithmetic `$(( ))`, here-strings, `$?`/`$#`/`$$`/`$!`.
In zsh scripts it is skipped (zsh does not split unquoted parameters by default).
Deliberate splitting (`set -- $list`, `for w in $words`) should be commented and
suppressed, or replaced with an array.

**SH004 rm -r.** If `DIR` is empty, `rm -rf "$DIR"/` becomes `rm -rf /`. Use
`rm -rf -- "${DIR:?}"/` (aborts with "parameter null or not set"), plus `set -u`. A
nearby `[ -n "$DIR" ]` or `[[ -d $DIR ]]` lowers the finding to low; still prefer `:?`
because the check and the `rm` drift apart over time.

**SH005 cd.** `cd "$dir" || exit 1`, or `cd "$dir" || return` inside functions. With
`set -e` the check is skipped, but note that `set -e` is ignored inside functions called
from `if`, `&&` or `||`.

**SH007 curl | sh.** A truncated download runs a partial script; the server can serve
different content to `curl` than to a browser. Download to a file, verify a checksum or
signature that is pinned in the repository, then run it:
```bash
curl -fsSLo install.sh https://example.com/install.sh
echo "<sha256>  install.sh" | sha256sum -c -      # macOS: shasum -a 256 -c
sh install.sh
```

**SH008 eval.** Replace with arrays for building commands (`cmd=(rsync -a); cmd+=(--delete); "${cmd[@]}"`),
`printf -v "$name" '%s' "$value"` (bash) for dynamic assignment, or `case` for dispatch.
`eval "$(ssh-agent -s)"`-style lines are an accepted idiom: suppress with a comment.

**SH010 ls.** `for f in ./*.log; do [ -e "$f" ] || continue; ...; done` (the `-e` test
handles "no match"), or `find . -name '*.log' -print0 | while IFS= read -r -d '' f; do`.
Counting files: `set -- ./*; echo $#` (sh) or `shopt -s nullglob; files=(*); echo ${#files[@]}`.

**SH012 /tmp.** Another user can pre-create `/tmp/deploy.log` as a symlink to a file you
own. Use `tmp=$(mktemp)` / `tmpdir=$(mktemp -d)` and `trap 'rm -rf -- "$tmpdir"' EXIT`.
`mktemp /tmp/name.XXXXXX` lines are not reported.

**SH014 trap.** Put `trap 'rm -rf -- "$tmpdir"' EXIT` on the line after `mktemp`. In bash,
`EXIT` also runs after `set -e` failures; add `INT TERM` in sh if you need cleanup on Ctrl-C.

**SH015 masking.** `local out=$(cmd)` returns the status of `local` (0). Split it:
`local out; out=$(cmd)`.

**SH016 xargs.** `find . -name '*.bak' -print0 | xargs -0 rm --`, or simply
`find . -name '*.bak' -exec rm -- {} +`.

**SH019 sudo redirect.** In `sudo echo x > /etc/hosts` your shell opens `/etc/hosts`
before `sudo` starts, so the write runs as you: `Permission denied` on root-owned files, or
a file owned by the wrong user when the directory is writable. Use
`echo x | sudo tee /etc/hosts >/dev/null` (`tee -a` for `>>`), or quote the whole command
for a root shell: `sudo sh -c 'echo x > /etc/hosts'`. Redirects to `/dev/null`, `/dev/std*`,
`/dev/tty` and `>&2` are not reported.

## Known false positives

- Heredoc bodies are skipped entirely; unquoted variables in them are fine.
- The lexer is line-based: a `$(...)` spanning several lines, or `case` patterns with `)`
  inside `$( )`, can confuse quoting detection. Suppress the line.
- `SH012` reports any literal `/tmp/x` path, including a well-known socket path you do not
  create. Suppress it with a reason.
- `SH013` cannot tell a deliberately world-writable shared folder (`chmod 1777` with the
  sticky bit is not reported) from a mistake.

## ShellCheck

`--shellcheck` runs `shellcheck -f json FILE` when it is on PATH and merges the results
as `SCxxxx` ids (error=high, warning=medium, info=low, style=info). Install it with
`apt install shellcheck`, `brew install shellcheck`, or use the official container image.
Wiki: https://www.shellcheck.net/wiki/
