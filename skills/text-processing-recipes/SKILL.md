---
name: text-processing-recipes
description: Write correct one-liners and pipelines with awk, sed, grep, cut, sort, uniq, tr, xargs, find and jq. A preview script inspects the input first (CSV/TSV/whitespace columns/JSON/JSON Lines, field numbers with header names, CRLF line endings, BOM, quoted delimiters, ragged rows, invalid UTF-8) and suggests matching awk/cut/jq commands; cheat sheets cover awk, sed (GNU and BSD), jq, CSV handling and pipelines. Use when the user asks to extract columns, filter, count, sum, group, deduplicate, join files, replace text in many files, parse logs, convert CSV/JSON, or asks "how do I do X with awk/sed/jq", or when a one-liner gives wrong results because of spaces, quotes, \r or locale.
license: MIT
compatibility: Python 3.8+ standard library only for the preview script. Recipes target POSIX awk/sed/grep with GNU/BSD notes; jq 1.6+.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Text processing recipes

Look at the data before writing the command, test on a sample, then run on the full input.
Most broken one-liners come from a wrong assumption about delimiters, quoting or line endings.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Get column 3 of this CSV", "sum the bytes per IP in access.log", "count errors per hour"
- "Replace X with Y in all .conf files", "delete lines matching", "print between two markers"
- "Turn this JSON into CSV", "filter these JSON lines", "merge two files on a key"
- A one-liner prints nothing, the wrong column, or numbers that do not add up

## When not to use

- Real CSV with quoted fields, multi-line cells or Excel exports at scale: a CSV-aware tool
  (Python `csv`, `mlr`, `csvkit`, `duckdb`) is more reliable; see [references/csv.md](references/csv.md)
- Data transformations that grow past ~3 pipeline stages or need state: write a small
  Python or awk script file instead of a one-liner
- Editing structured config (YAML, TOML, JSON) in place: use a parser (`yq`, `jq`, Python)

## Workflow

1. **Preview the input** (read-only):
   ```bash
   python3 scripts/field_preview.py data.csv
   python3 scripts/field_preview.py access.log --json
   head -c 2000 data.txt | python3 scripts/field_preview.py -
   ```
   It reports the format, the field numbers (`$1`, `$2`, ...) with header names and
   sample values, and warnings: CRLF (`\r` at the end of the last field), BOM, quoted
   delimiters, ragged rows, invalid UTF-8. Fix those first (for example `tr -d '\r'`).
   `--strict` exits 1 when there are warnings.
2. **Pick the tool**:
   | Task | Tool |
   | --- | --- |
   | filter lines by pattern | `grep -E` (`-F` for fixed strings, `-v` invert, `-c` count) |
   | pick columns, compute, group, sum | `awk` ([references/awk.md](references/awk.md)) |
   | substitute, delete or print ranges of lines | `sed` ([references/sed.md](references/sed.md)) |
   | fixed single-character delimiter, no quotes | `cut -d, -f2` |
   | JSON / JSON Lines | `jq` ([references/jq.md](references/jq.md)) |
   | sort, dedupe, top-N, set operations | `sort`, `uniq -c`, `comm`, `join` ([references/pipelines.md](references/pipelines.md)) |
   | many files | `find ... -print0 \| xargs -0` or `find ... -exec ... {} +` |
3. **Write the command and test it on a sample**: `head -n 20 file | ...`. Show the user
   the sample output next to the command.
4. **Handle the edge cases** before the full run:
   - Header row: `NR > 1` in awk, `tail -n +2`.
   - Locale: `LC_ALL=C` for byte-wise sort/grep speed and stable `sort` order; leave the
     locale alone when the data has non-ASCII text you need to match by character.
   - Empty input: `awk 'END { print sum + 0 }'` prints 0 instead of an empty line.
   - Numbers: awk treats `1,234` as 1; strip thousands separators first.
   - File names with spaces: `-print0` / `-0`, quote `"$f"`.
5. **In-place edits** (sed -i, perl -pi) change files irreversibly: show a preview first
   (`sed -n 's/old/new/p' file` or `grep -rn old .`), suggest `git diff` or a backup
   (`sed -i.bak`), and only run on the real files after the user confirms. Remember
   `sed -i` differs between GNU and BSD/macOS (see [references/sed.md](references/sed.md)).
6. **Give the final command** with a one-line explanation of each stage.

## Output

```
Input: access.log, whitespace columns, LF, no header ($1 = IP, $10 = bytes)

awk '$9 >= 500 { n[$1]++ } END { for (ip in n) print n[ip], ip }' access.log | sort -rn | head
  $9 >= 500       status code 5xx
  n[$1]++         count per client IP
  sort -rn | head top 10

Sample (first 1,000 lines):
  12 203.0.113.5
   3 198.51.100.7
```
