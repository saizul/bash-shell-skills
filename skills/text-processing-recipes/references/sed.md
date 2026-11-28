# sed recipes

Use `sed -E` (extended regex: `+ ? | ()` without backslashes); GNU, BSD and BusyBox sed
all support it. Test without `-i` first: the output goes to the terminal.

## Substitute

```bash
sed 's/old/new/' f            # first match per line
sed 's/old/new/g' f           # all matches
sed 's|/usr/local|/opt|g' f   # other delimiter for paths
sed -E 's/([0-9]+)-([0-9]+)/\2-\1/' f      # groups
sed 's/[[:space:]]*$//' f     # trim trailing whitespace
sed -E 's/^[[:space:]]+//' f  # trim leading
sed 's/\r$//' f               # CRLF -> LF (GNU, BusyBox; BSD sed: use tr -d '\r')
sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml   # extract a value
```

Variables: double quotes and a delimiter that cannot occur in the value:
`sed "s|@HOST@|$host|g" tmpl`. Values containing `|`, `&` or `\` must be escaped first:
`esc=$(printf '%s' "$v" | sed 's/[|&\\]/\\&/g')`.

## Print and delete

```bash
sed -n '10,20p' f             # lines 10-20
sed -n '/BEGIN/,/END/p' f     # between markers (inclusive)
sed '/^#/d; /^$/d' f          # drop comments and empty lines
sed '1d' f                    # drop header
sed '$d' f                    # drop last line
sed -n '$p' f                 # last line (or: tail -n 1)
sed '/pattern/q' f            # print up to and including the first match, then stop
```

## Insert and append (portable form)

GNU allows `sed '1i text'`; BSD needs the backslash-newline form, which GNU also accepts:

```bash
sed '1i\
first line
' f
sed '/^\[server\]/a\
port = 8080
' f
```

## In-place editing

| sed | in place | backup |
| --- | --- | --- |
| GNU | `sed -i 's/a/b/' f` | `sed -i.bak 's/a/b/' f` |
| BSD / macOS | `sed -i '' 's/a/b/' f` | `sed -i .bak 's/a/b/' f` |
| both | `sed -i.bak 's/a/b/' f && rm f.bak` | `sed -i.bak ...` (attached suffix) |

Most portable: `sed 's/a/b/' f > f.tmp && mv f.tmp f` (note: `mv` resets permissions
to those of `f.tmp`; use `cat f.tmp > f && rm f.tmp` to keep them).

Many files, previewed first:

```bash
grep -rlZ 'old.example.com' --include='*.conf' . | xargs -0 sed -n 's/old\.example\.com/new.example.com/gp'
grep -rlZ 'old.example.com' --include='*.conf' . | xargs -0 sed -i.bak 's/old\.example\.com/new.example.com/g'
```

(`grep -Z` is GNU and BSD grep; BusyBox: use `find ... -exec grep -l ... {} +`.)

## Gotchas

- `.` in the pattern matches any character: escape dots in domains and IPs.
- `sed` works line by line; matching across lines needs `N` loops. Prefer awk or perl
  (`perl -0pe 's/a\nb/c/g'`) for multi-line edits.
- `&` in the replacement means "the whole match": write `\&` for a literal ampersand.
- `\n` in the replacement is a newline in GNU sed but not in BSD sed.
- `\+`, `\?`, `\|` in basic regex are GNU-only: use `-E`.
