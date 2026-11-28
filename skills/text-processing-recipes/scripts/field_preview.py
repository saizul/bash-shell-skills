#!/usr/bin/env python3
"""Inspect a text file before writing awk/cut/sed/jq for it: delimiter, field numbers, CRLF, BOM, quoting.

Prints the detected format (CSV, TSV, whitespace columns, JSON, JSON Lines), a
table of field numbers with header names and sample values, and warnings that
break one-liners (CRLF line endings, a BOM, quoted delimiters, ragged rows,
invalid UTF-8, no final newline). Suggests matching awk/cut/jq commands.
Read-only, Python standard library only.

Exit codes: 0 = ok, 1 = warnings and --strict, 2 = error.
"""

from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import sys

CANDIDATES = [",", "\t", ";", "|", ":"]
NAMES = {",": "comma", "\t": "tab", ";": "semicolon", "|": "pipe", ":": "colon", " ": "whitespace"}


def detect(data: bytes, scan_lines: int = 10000) -> dict:
    warnings: list[str] = []
    info: dict = {}
    if data.startswith(b"\xef\xbb\xbf"):
        warnings.append(
            "UTF-8 BOM at the start: the first field name gets an invisible prefix (strip with sed '1s/^\\xEF\\xBB\\xBF//')"
        )
        data = data[3:]
    elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
        warnings.append("UTF-16 file: convert first with iconv -f UTF-16 -t UTF-8")
        data = data.decode("utf-16", errors="replace").encode("utf-8")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        warnings.append(
            f"not valid UTF-8 (byte {exc.start}): use LC_ALL=C for grep/sed/awk or iconv -f LATIN1 -t UTF-8"
        )
        text = data.decode("utf-8", errors="replace")
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf and lf:
        warnings.append(f"mixed line endings ({crlf} CRLF, {lf} LF): normalise with tr -d '\\r' or dos2unix")
        info["line_endings"] = "mixed"
    elif crlf:
        warnings.append(
            "CRLF line endings: the last field ends in \\r, so $NF == \"x\" never matches; use tr -d '\\r' first"
        )
        info["line_endings"] = "CRLF"
    elif cr and not lf:
        warnings.append("old Mac CR line endings: convert with tr '\\r' '\\n'")
        info["line_endings"] = "CR"
    else:
        info["line_endings"] = "LF"
    if text and not text.endswith(("\n", "\r")):
        warnings.append('no newline at end of file: while read loops skip the last line (use || [ -n "$line" ])')
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    sample = lines[:scan_lines]
    info["lines_scanned"] = len(sample)
    stripped = text.lstrip()
    if not sample:
        return {"format": "empty", "warnings": warnings, **info, "fields": [], "suggestions": []}

    # JSON / JSON Lines
    if stripped.startswith(("{", "[")):
        try:
            doc = json.loads(text)
            keys = (
                list(doc.keys())
                if isinstance(doc, dict)
                else (list(doc[0].keys()) if doc and isinstance(doc[0], dict) else [])
            )
            return {
                "format": "json",
                "warnings": warnings,
                **info,
                "fields": [{"index": i + 1, "name": k} for i, k in enumerate(keys)],
                "suggestions": _jq_suggestions(keys, isinstance(doc, list)),
            }
        except ValueError:
            pass
        objs = 0
        keys: list[str] = []
        first_obj: dict = {}
        for ln in sample:
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except ValueError:
                objs = -1
                break
            objs += 1
            if isinstance(obj, dict):
                first_obj = first_obj or obj
                keys += [k for k in obj if k not in keys]
        if objs > 0:
            return {
                "format": "jsonl",
                "warnings": warnings,
                **info,
                "fields": [
                    {"index": i + 1, "name": k, "sample": json.dumps(first_obj.get(k))[:40] if k in first_obj else ""}
                    for i, k in enumerate(keys)
                ],
                "suggestions": _jq_suggestions(keys, False, lines=True),
            }

    # delimiter: the candidate with the most consistent non-zero count per line
    best, best_score = None, 0.0
    head = [ln for ln in sample[:200] if ln.strip()]
    spaces = sum(ln.count(" ") for ln in head)
    for d in CANDIDATES:
        if d == ":" and spaces >= sum(ln.count(":") for ln in head):
            continue  # timestamps and URLs, not a colon-separated file
        if not any(d in ln for ln in head):
            continue
        counts = [len(r) - 1 for r in csv.reader(io.StringIO("\n".join(head)), delimiter=d)]
        if not counts or max(counts) == 0:
            continue
        mode, freq = collections.Counter(counts).most_common(1)[0]
        if mode == 0:
            continue
        score = freq / len(counts) + min(mode, 20) / 100
        if score > best_score:
            best, best_score = d, score
    if best is None or best_score < 0.6:
        best = " "
    info["delimiter"] = NAMES[best]

    if best == " ":
        rows = [ln.split() for ln in sample]
    else:
        rows = list(csv.reader(io.StringIO("\n".join(sample)), delimiter=best))
        raw_counts = [ln.count(best) + 1 for ln in sample]
        parsed_counts = [len(r) for r in rows]
        if len(rows) == len(sample) and raw_counts != parsed_counts:
            info["quoted_delimiters"] = True
            warnings.append(
                f"quoted fields contain the {NAMES[best]} delimiter: awk -F and cut will split inside quotes; "
                "use a CSV-aware tool (python3 csv module, mlr, csvkit) or the recipes in references/csv.md"
            )
    if best != " " and any('"' in ln for ln in sample[:200]):
        info["quoted"] = True
    counts = collections.Counter(len(r) for r in rows if r)
    if len(counts) > 1:
        common = counts.most_common(1)[0][0]
        odd = sum(n for k, n in counts.items() if k != common)
        warnings.append(
            f"ragged rows: most have {common} fields, {odd} row(s) differ (min {min(counts)}, max {max(counts)})"
        )
    if best == " " and any("\t" in ln for ln in sample[:50]):
        warnings.append("tabs and spaces both separate columns: awk's default splitting handles it, cut -d' ' does not")

    header = rows[0] if rows else []
    second = rows[1] if len(rows) > 1 else []
    looks_header = bool(header) and all(not _is_number(h) for h in header) and any(_is_number(v) for v in second)
    info["header"] = looks_header
    fields = []
    for i, name in enumerate(header):
        fields.append(
            {
                "index": i + 1,
                "name": name if looks_header else "",
                "sample": (second[i] if looks_header and i < len(second) else name)[:40],
            }
        )
    fmt = {",": "csv", "\t": "tsv", " ": "columns"}.get(best, "delimited")
    return {"format": fmt, "warnings": warnings, **info, "fields": fields, "suggestions": _suggest(best, fields, info)}


def _is_number(s: str) -> bool:
    try:
        float(s.replace(",", ""))
        return True
    except ValueError:
        return False


def _suggest(d: str, fields: list[dict], info: dict) -> list[str]:
    if not fields:
        return []
    n = min(len(fields), 3)
    col = fields[n - 1]
    awk_f = {"\t": "-F'\\t' ", " ": ""}.get(d, f"-F'{d}' ")
    cut_d = {"\t": "", " ": None}.get(d, f"-d'{d}' ")
    skip = "NR > 1 && " if info.get("header") else ""
    out = [
        f"awk {awk_f}'{{print ${col['index']}}}' FILE        # field {col['index']}"
        + (f" ({col['name']})" if col["name"] else "")
    ]
    if cut_d is not None:
        out.append(f"cut {cut_d}-f{col['index']} FILE")
    out.append(f"awk {awk_f}'{skip}${col['index']} != \"\" {{n++}} END {{print n+0}}' FILE   # count non-empty")
    if d != " ":
        out.append(f"awk {awk_f}'NF != {len(fields)}' FILE                      # rows with a different field count")
    if info.get("quoted_delimiters"):
        delim = "\\t" if d == "\t" else d
        out.insert(
            0,
            f"python3 -c 'import csv,sys; [print(r[{col['index'] - 1}]) for r in csv.reader(sys.stdin, "
            f'delimiter="{delim}")]\' < FILE   # CSV-aware (awk/cut below split inside quotes)',
        )
    if info.get("line_endings") in ("CRLF", "mixed"):
        out.insert(0, "tr -d '\\r' < FILE > FILE.lf                       # fix line endings first")
    return out


def _jq_suggestions(keys: list[str], is_list: bool, lines: bool = False) -> list[str]:
    k = keys[0] if keys else "key"
    sel = ".[]" if is_list else "."
    out = [f"jq -r '{sel} | .{k}' FILE" if not lines else f"jq -r '.{k}' FILE"]
    sel = sel if not lines else "."
    if keys:
        cols = ", ".join(f".{x}" for x in keys[:3])
        prefix = "" if sel == "." else f"{sel} | "
        out.append(f"jq -r '{prefix}[{cols}] | @tsv' FILE      # to TSV for awk/sort")
    if lines:
        out.append("jq -s 'length' FILE                          # count records")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Preview fields and format problems of a text file before scripting it.")
    p.add_argument("path", help="file to inspect, or - for stdin")
    p.add_argument("--lines", type=int, default=10000, help="lines to scan (default 10000)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--strict", action="store_true", help="exit 1 when there are warnings")
    args = p.parse_args(argv)
    try:
        if args.path == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(args.path, "rb") as fh:
                data = fh.read(64 * 1024 * 1024)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    res = detect(data, args.lines)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        extra = f", delimiter: {res['delimiter']}" if res.get("delimiter") else ""
        hdr = ", header row" if res.get("header") else ""
        print(
            f"format: {res['format']}{extra}{hdr}, line endings: {res.get('line_endings')}, scanned {res.get('lines_scanned', 0)} lines"
        )
        if res["fields"]:
            print("\n  #   name                  sample")
            for f in res["fields"]:
                print(f"  ${f['index']:<3} {f.get('name', '')[:20]:<21} {f.get('sample', '')}")
        for w in res["warnings"]:
            print(f"\nWARNING: {w}")
        if res["suggestions"]:
            print("\nstarting points:")
            for s in res["suggestions"]:
                print(f"  {s}")
    return 1 if args.strict and res["warnings"] else 0


if __name__ == "__main__":
    sys.exit(main())
