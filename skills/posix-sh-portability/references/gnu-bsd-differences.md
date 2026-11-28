# GNU vs BSD/macOS/BusyBox command differences

Linux distributions ship GNU coreutils, sed, grep and findutils (Alpine ships BusyBox).
macOS and the BSDs ship BSD versions. Users can install GNU tools on macOS
(`brew install coreutils gnu-sed grep findutils`, prefixed `g`: `gsed`, `gdate`), but a
script should not silently depend on that.

| Id | GNU form | Problem elsewhere | Portable form |
| --- | --- | --- | --- |
| GNU001 | `sed -i 's/a/b/' f` | BSD sed reads `'s/a/b/'` as the backup suffix | `sed 's/a/b/' f > f.tmp && mv f.tmp f`, or `sed -i.bak ... f && rm f.bak` (works on both) |
| GNU001 | `sed -i '' 's/a/b/' f` (BSD) | GNU sed reads `''` as the script | same as above |
| GNU002 | `readlink -f "$0"` | missing on macOS before 12.3 and some BSDs | `dir=$(cd -- "$(dirname -- "$0")" && pwd -P)` |
| GNU003 | `date -d '1 day ago' +%F` | BSD: `date -v-1d +%F`; BusyBox `-d` accepts fewer formats | do date math on epoch seconds, or require GNU date / python3 explicitly |
| GNU003 | `date -d @1700000000` | BSD: `date -r 1700000000` | awk `strftime` is missing from BWK awk (macOS); prefer python3 if available |
| GNU004 | `grep -P '\d+'` | no `-P` on BSD grep (macOS) or BusyBox | `grep -E '[0-9]+'`; `\s` -> `[[:space:]]`, `\w` -> `[[:alnum:]_]` |
| GNU005 | `xargs -r` | not POSIX | BSD xargs does not run on empty input by default; or check input first |
| GNU006 | `stat -c %s f` | BSD: `stat -f %z f` | size: `wc -c < f`; mtime compare: `find f -newer ref` |
| GNU007 | `find . -printf '%p\n'` | GNU-only | `find . -exec printf '%s\n' {} +` |
| GNU008 | `sort -V` | missing on older macOS/BusyBox | `sort -t. -k1,1n -k2,2n -k3,3n` for x.y.z versions |
| GNU009 | `base64 -w0` | BSD base64 has no `-w` | `base64 \| tr -d '\n'` |
| GNU010 | `tac f` | not on macOS | `tail -r f` (BSD) or `awk '{a[NR]=$0} END {for (i=NR;i;i--) print a[i]}' f` |
| GNU010 | `timeout 10 cmd` | not on macOS by default | `perl -e 'alarm shift; exec @ARGV' 10 cmd` |
| GNU010 | `nproc` | not on macOS | `getconf _NPROCESSORS_ONLN` |
| GNU010 | `sha256sum f` | macOS: `shasum -a 256 f` | `if command -v sha256sum >/dev/null; then ...; else shasum -a 256; fi` |
| GNU011 | `getopt -o ab: --long ...` | BSD getopt cannot do long options or spaces | the `getopts` builtin, or a `while case` loop |
| GNU012 | `cp --parents`, `grep --color`, long options | BSD tools mostly accept short options only | use the POSIX short option |

## Other differences that bite

- `sed` regex: `\+`, `\?`, `\|` are GNU extensions in basic regex. Use `sed -E` with `+ ? |`
  (supported by GNU, BSD and BusyBox sed).
- `sed` `a`, `i`, `c` commands: BSD needs a backslash and a newline (`sed '1i\` newline `text`).
- `echo` interprets `\n` in dash but not in bash: always use `printf`.
- `mktemp`: `mktemp -t prefix` differs; `mktemp "${TMPDIR:-/tmp}/name.XXXXXX"` works everywhere.
- `ls` output format differs; never parse it.
- `awk`: macOS ships BWK awk (one true awk), Debian mawk, others gawk. Avoid gawk-only
  features (`gensub`, `asort`, `PROCINFO`, `@include`) and check `strftime` / `length(array)` on
  your oldest target.
- `wc -l` pads with spaces on macOS: use `$(( $(wc -l < f) ))` or `tr -d ' '`.
- `du -b`, `ls --time-style`, `cp -t`: GNU-only.
- `tar`: BSD tar (libarchive) and GNU tar mostly agree on `-czf`/`-xzf`; `--transform`,
  `--wildcards` are GNU-only.
