# Pipelines: grep, sort, uniq, cut, tr, comm, join, xargs, find

## grep

```bash
grep -E 'error|fatal' app.log          # extended regex
grep -F 'a.b[c]' f                     # fixed string, no regex
grep -i -w 'timeout' f                 # case-insensitive, whole word
grep -v '^#' f                         # invert
grep -c ERROR f                        # count matching lines
grep -o -E '[0-9]{3}-[0-9]{4}' f       # only the match
grep -rn --include='*.py' 'TODO' .     # recursive with line numbers
grep -A2 -B1 'panic' f                 # context
grep -q pattern f && echo found        # exit status only
```

`grep -P` (Perl regex) is GNU-only. In scripts, `grep` exits 1 when nothing matches: with
`set -e` write `grep ... || true` where "no match" is normal.

## sort and uniq

```bash
sort f | uniq -c | sort -rn | head     # top values by frequency
sort -u f                              # unique lines
sort -t, -k3,3n f                      # numeric by 3rd comma field
sort -t, -k2,2 -k3,3nr f               # by field 2, then field 3 descending
sort -h sizes.txt                      # human sizes (1K 2M), GNU and recent BSD
LC_ALL=C sort f                        # byte order: fast and stable across machines
sort -m a.sorted b.sorted              # merge already sorted files
```

`uniq` only removes adjacent duplicates: sort first (or `awk '!seen[$0]++'`).
`-k3` means "from field 3 to the end of the line"; use `-k3,3` for one field.

## cut, tr, paste, column

```bash
cut -d: -f1,7 /etc/passwd
cut -c1-10 f                           # characters (bytes in some implementations)
tr 'a-z' 'A-Z' < f                     # or '[:lower:]' '[:upper:]'
tr -s ' ' < f                          # squeeze repeated spaces
tr -d '\r' < win.txt > unix.txt
paste -sd, f                           # join lines with commas
paste a b                              # columns side by side (tab)
column -t -s, f.csv                    # align a simple CSV for reading
```

## comm and join (sorted input)

```bash
comm -12 <(sort a) <(sort b)           # lines in both (bash; in sh use temp files)
comm -23 <(sort a) <(sort b)           # only in a
join -t, -1 1 -2 2 <(sort -t, -k1,1 users.csv) <(sort -t, -k2,2 orders.csv)
```

## find and xargs

```bash
find . -type f -name '*.log' -mtime +30                  # older than 30 days
find . -type f -size +100M -exec ls -lh {} +
find . -name '*.tmp' -print0 | xargs -0 rm --
find . -name '*.py' -exec grep -l 'import os' {} +
find . -type f -newer marker.txt                         # changed since marker
find . -name node_modules -prune -o -name '*.js' -print  # skip a folder
xargs -n1 -P4 curl -fsSO < urls.txt                      # 4 in parallel (-P is not POSIX, but GNU and BSD have it)
```

Put `-delete` last: `find . -delete -name '*.tmp'` deletes everything. Always run the
same `find` without `-delete` first.

## Counting things

```bash
wc -l < f                              # lines (no file name in the output)
grep -c . f                            # non-empty lines
find . -type f | wc -l                 # files (wrong for names with newlines; fine in practice)
du -sh -- */ | sort -h                 # folder sizes
```

## Safety in pipelines

- Use `set -o pipefail` in bash scripts so a failing first stage is noticed.
- `cmd | head` may make `cmd` exit with SIGPIPE (141); that is expected.
- Never parse `ls`; use globs or `find`.
- Redirecting to the input file truncates it first: `sort f > f` empties `f`. Use
  `sort -o f f` or a temp file.
