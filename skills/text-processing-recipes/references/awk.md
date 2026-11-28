# awk recipes

POSIX awk unless marked. `$0` is the line, `$1..$NF` the fields, `NR` the line number,
`FNR` the line number in the current file, `NF` the number of fields.

## Fields and separators

```bash
awk '{print $3}' f                         # whitespace-separated (runs of spaces/tabs)
awk -F, '{print $2}' f                     # comma (no quoted commas!)
awk -F'\t' -v OFS='\t' '{print $1, $3}' f  # tab in, tab out
awk -F: '$3 >= 1000 {print $1}' /etc/passwd
awk '{print $NF}' f                        # last field
awk '{print $(NF-1)}' f                    # second to last
awk '{$2 = ""; print}' f                   # drop field 2 (leaves a double separator)
awk 'BEGIN {FS = OFS = ","} {$3 = toupper($3)} 1' f   # modify a field, keep the rest
```

## Filter

```bash
awk 'NR > 1' f                             # skip header
awk 'NR == 10, NR == 20' f                 # lines 10-20
awk '/start/,/end/' f                      # between markers (inclusive)
awk '$5 > 100 && $2 == "GET"' f
awk 'length($0) > 120' f
awk '!seen[$0]++' f                        # dedupe, keep order (unlike sort -u)
awk '!seen[$1]++' f                        # first line per key
awk 'NF' f                                 # drop empty lines
```

## Aggregate

```bash
awk '{s += $3} END {print s + 0}' f                                  # sum (0 on empty input)
awk '{s += $3; n++} END {if (n) printf "%.2f\n", s / n}' f           # average
awk '{c[$1]++} END {for (k in c) print c[k], k}' f | sort -rn        # count per key
awk '{s[$1] += $2} END {for (k in s) print k, s[k]}' f               # sum per key
awk 'NR == 1 || $2 > max {max = $2; line = $0} END {print line}' f   # row with max
awk '{print > ($1 ".txt")}' f                                        # split by key into files
```

`for (k in a)` order is unspecified: pipe into `sort`.

## Logs

```bash
# combined access log: $1 IP, $4 [time, $6 "METHOD, $7 path, $9 status, $10 bytes
awk '$9 ~ /^5/ {print $7}' access.log | sort | uniq -c | sort -rn | head
awk '{b[$1] += $10} END {for (ip in b) print b[ip], ip}' access.log | sort -rn | head
awk -F'[][]' '{split($2, t, ":"); h[t[2]]++} END {for (x in h) print x, h[x]}' access.log | sort
```

## Two files (join on a key)

```bash
# print lines of b.csv whose first column appears in a.csv
awk -F, 'NR == FNR {keep[$1]; next} $1 in keep' a.csv b.csv
# add the name from users.csv (id,name) to orders.csv (order,id,amount)
awk -F, -v OFS=, 'NR == FNR {name[$1] = $2; next} {print $0, name[$2]}' users.csv orders.csv
```

## Formatting

```bash
awk '{printf "%-20s %10.2f\n", $1, $2}' f
awk -v OFS='\t' '{$1 = $1; print}' f          # re-split and join with tabs
awk 'BEGIN {printf "%s", "no newline"}'
```

## Passing shell variables

```bash
awk -v min="$MIN" '$3 > min' f                # never splice "$VAR" into the program text
ENVIRON["HOME"]                                # read environment variables
```

## Gotchas

- `awk '{print $1,$2}'` puts OFS (a space) between; `$1 $2` concatenates.
- Numbers vs strings: `$1 == "01"` is false for `1` in some awks; force numbers with `$1 + 0`.
- CRLF input: the last field ends in `\r`; `sub(/\r$/, "")` or `tr -d '\r'` first.
- `-F,` does not understand quoted CSV; see `csv.md`.
- mawk (Debian default) is fast but lacks some gawk features; BWK awk on macOS too.
  Avoid `gensub`, `asort`, `strftime` (not POSIX) unless you require gawk.
- Big files: `LC_ALL=C awk ...` is often much faster.
