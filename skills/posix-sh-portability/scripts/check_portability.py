#!/usr/bin/env python3
"""Find bashisms in POSIX sh scripts and GNU-only command flags that break on macOS/BSD/BusyBox.

Read-only and offline, Python standard library only. Bashism checks (PX...) run on
scripts with a #!/bin/sh, dash or ash shebang (or no shebang); --assume-sh applies them
to bash scripts you want to port. GNU/BSD checks (GNU...) run on every script.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SEVERITIES = ["info", "low", "medium", "high"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
SHEBANG_RE = re.compile(r"^#!\s*(\S+)(?:\s+(\S+))?")
HEREDOC_RE = re.compile(r"<<(-?)\s*(\\?)(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\3")
DISABLE_RE = re.compile(r"portability:\s*disable=([A-Z0-9,\s]+)")
SH_LIKE = {"sh", "dash", "ash", "unknown", "posix"}
CMD = r"(?:^|[;&|(!{]|\bthen|\bdo|\belse|\bif|\bwhile|\buntil)\s*"


# --------------------------------------------------------------------------- lexer
def scan(text: str) -> list[tuple[str, str]]:
    """Split a script into lines with a per-character context string.

    Context characters: c code, q quote delimiter, s single-quoted, d double-quoted,
    a arithmetic, # comment, h heredoc body. Good enough for linting, not a parser.
    """
    out: list[tuple[str, str]] = []
    stack: list[list] = []  # [kind, depth]; kinds: sq, ansi, dq, sub, bt, arith
    pending: list[tuple[str, bool]] = []
    heredoc: tuple[str, bool] | None = None
    for line in text.split("\n"):
        if heredoc is not None:
            delim, strip = heredoc
            out.append((line, "h" * len(line)))
            check = line.rstrip("\r")
            if (check.lstrip("\t") if strip else check) == delim:
                heredoc = pending.pop(0) if pending else None
            continue
        ctx: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            top = stack[-1][0] if stack else "code"
            if top in ("sq", "ansi"):
                if top == "ansi" and ch == "\\" and i + 1 < n:
                    ctx += ["s", "s"]
                    i += 2
                    continue
                if ch == "'":
                    stack.pop()
                    ctx.append("q")
                else:
                    ctx.append("s")
                i += 1
                continue
            if top == "dq":
                if ch == "\\" and i + 1 < n:
                    ctx += ["d", "d"]
                    i += 2
                    continue
                if ch == '"':
                    stack.pop()
                    ctx.append("q")
                    i += 1
                    continue
                if line.startswith("$((", i):
                    stack.append(["arith", 2])
                    ctx += ["a", "a", "a"]
                    i += 3
                    continue
                if line.startswith("$(", i):
                    stack.append(["sub", 1])
                    ctx += ["c", "c"]
                    i += 2
                    continue
                if ch == "`":
                    stack.append(["bt", 0])
                    ctx.append("c")
                    i += 1
                    continue
                ctx.append("d")
                i += 1
                continue
            if top == "arith":
                if ch == "(":
                    stack[-1][1] += 1
                elif ch == ")":
                    stack[-1][1] -= 1
                    if stack[-1][1] <= 0:
                        stack.pop()
                ctx.append("a")
                i += 1
                continue
            # code-like: code, sub, bt
            if ch == "\\" and i + 1 < n:
                ctx += ["c", "c"]
                i += 2
                continue
            if ch == "#" and (i == 0 or line[i - 1] in " \t;|&("):
                ctx += ["#"] * (n - i)
                break
            if ch == "'":
                stack.append(["sq", 0])
                ctx.append("q")
                i += 1
                continue
            if ch == "$" and i + 1 < n and line[i + 1] == "'":
                stack.append(["ansi", 0])
                ctx += ["c", "q"]
                i += 2
                continue
            if ch == '"':
                stack.append(["dq", 0])
                ctx.append("q")
                i += 1
                continue
            if line.startswith("$((", i):
                stack.append(["arith", 2])
                ctx += ["a", "a", "a"]
                i += 3
                continue
            if line.startswith("((", i) and (i == 0 or line[i - 1] in " \t;&|"):
                stack.append(["arith", 2])
                ctx += ["a", "a"]
                i += 2
                continue
            if line.startswith("$(", i):
                stack.append(["sub", 1])
                ctx += ["c", "c"]
                i += 2
                continue
            if ch == "`":
                if top == "bt":
                    stack.pop()
                else:
                    stack.append(["bt", 0])
                ctx.append("c")
                i += 1
                continue
            if top == "sub":
                if ch == "(":
                    stack[-1][1] += 1
                elif ch == ")":
                    stack[-1][1] -= 1
                    if stack[-1][1] <= 0:
                        stack.pop()
            if ch == "<" and line.startswith("<<", i) and not line.startswith("<<<", i) and line[i - 1 : i] != "<":
                m = HEREDOC_RE.match(line, i)
                if m:
                    pending.append((m.group(4), m.group(1) == "-"))
                    ctx += ["c"] * (m.end() - i)
                    i = m.end()
                    continue
            ctx.append("c")
            i += 1
        out.append((line, "".join(ctx)))
        if pending and not any(k in ("sq", "dq", "ansi") for k, _ in stack):
            heredoc = pending.pop(0)
    return out


def view(line: str, ctx: str, keep: str = "cq") -> str:
    """Return the line with characters outside the kept contexts blanked."""
    return "".join(ch if c in keep else " " for ch, c in zip(line, ctx))


# Each rule: id, severity, view ("code" = quoted text blanked, "exp" = only single quotes
# blanked), regex, message, portable alternative.
BASHISMS = [
    (
        "PX001",
        "high",
        "code",
        r"(?:^|[\s;&|(!])\[\[\s",
        "[[ ]] is not POSIX",
        "use [ ] with quoted operands, or case for patterns",
    ),
    (
        "PX002",
        "medium",
        "code",
        r"(?:\[|\btest)\s(?:[^\]]*?\s)?==\s",
        "== in [ ] / test is not POSIX",
        "use a single = for string comparison",
    ),
    (
        "PX003",
        "medium",
        "code",
        r"(?:^|[\s;&|{])function\s+[A-Za-z_][\w-]*",
        "the function keyword is not POSIX",
        "write name() { ...; }",
    ),
    (
        "PX004",
        "high",
        "code",
        r"(?:^|[\s;&|])[A-Za-z_]\w*\+?=\(|\b(?:declare|typeset|local)\s+-[aA]\b|\b(?:mapfile|readarray)\b",
        "arrays are not available in sh",
        'use positional parameters (set -- a b c; "$@") or newline-separated strings',
    ),
    (
        "PX004",
        "high",
        "exp",
        r"\$\{[A-Za-z_]\w*\[",
        "array subscripts are not available in sh",
        'use set -- ... and "$@", or a while read loop',
    ),
    (
        "PX005",
        "medium",
        "code",
        r"\$'",
        "$'...' ANSI-C quoting is not POSIX in older shells",
        "use printf, e.g. tab=$(printf '\\t')",
    ),
    (
        "PX006",
        "high",
        "code",
        r"<<<",
        "here-strings (<<<) are not POSIX",
        "use printf '%s\\n' \"$var\" | cmd, or a heredoc",
    ),
    (
        "PX007",
        "high",
        "code",
        r"(?<![<>0-9&])&>>?|\|&",
        "&> and |& redirections are bash-only (dash runs the command in the background)",
        "use >file 2>&1, and 2>&1 | for pipes",
    ),
    ("PX008", "high", "code", CMD + r"source\s", "source is not POSIX (dash: 'source: not found')", "use . ./file"),
    ("PX009", "medium", "code", CMD + r"let\s", "let is not POSIX", "use x=$((x + 1))"),
    (
        "PX010",
        "high",
        "code",
        r"(?<![<>$\w])[<>]\(",
        "process substitution <( ) is bash-only",
        "use a temporary file (mktemp) or a pipe",
    ),
    (
        "PX011",
        "medium",
        "code",
        r"(?<![$])\{[A-Za-z0-9_./-]*(?:,|\.\.)[A-Za-z0-9_.,/-]*\}",
        "brace expansion {a,b} / {1..5} is not POSIX (sh prints it literally)",
        'list the words, or loop with while [ "$i" -le 5 ]',
    ),
    (
        "PX012",
        "medium",
        "exp",
        r"\$\{!|\$\{[A-Za-z_]\w*(?://?|\^\^?|,,?|@[QEPAa]\})|\$\{[A-Za-z_]\w*:(?![-=?+])\s*-?[\d$(]",
        "bash parameter expansion (substring, replace, case change, indirection) is not POSIX",
        "use ${var#pre} / ${var%suf}, or printf | sed / tr / cut",
    ),
    (
        "PX013",
        "medium",
        "exp",
        r"\$\{?(?:RANDOM|SECONDS|BASH_SOURCE|BASH_VERSION|BASH_REMATCH|PIPESTATUS|FUNCNAME|EUID|UID|HOSTNAME|OSTYPE|BASHPID|EPOCHSECONDS|EPOCHREALTIME|DIRSTACK|SHLVL)\b",
        "bash-only variable: empty in sh",
        "RANDOM: awk 'BEGIN{srand();print int(rand()*32768)}'; EUID/UID: id -u; HOSTNAME: hostname; script dir: $0",
    ),
    (
        "PX014",
        "medium",
        "code",
        r"\becho\s+-[neE]+\b",
        "echo options are not portable (dash prints '-e' literally)",
        "use printf '%s\\n' or printf with escapes",
    ),
    (
        "PX015",
        "medium",
        "code",
        CMD + r"read\s+(?:-r\s+)?-[a-qs-zA-Z]",
        "read -p/-a/-s/-t/-n/-d are bash extensions (POSIX read only has -r)",
        "printf 'prompt: ' >&2; read -r ans (stty -echo for secrets)",
    ),
    (
        "PX016",
        "info",
        "code",
        CMD + r"local\s",
        "local is not POSIX, but dash, ash and BusyBox support it (ksh93 does not)",
        "keep it if you only target dash/ash; otherwise use uniquely named variables",
    ),
    (
        "PX017",
        "high",
        "code",
        CMD + r"(?:select|shopt|pushd|popd|dirs|declare|typeset|disown|complete|compgen|bind|caller|enable|coproc)\b",
        "bash builtin not available in sh",
        "pushd/popd: (cd dir && ...); declare: plain assignment; shopt: remove",
    ),
    (
        "PX018",
        "medium",
        "code",
        r"\btrap\s.*\b(?:ERR|DEBUG|RETURN)\b",
        "trap ERR/DEBUG/RETURN are bash-only",
        "use set -e and trap '...' EXIT",
    ),
    (
        "PX019",
        "info",
        "code",
        r"\bset\s.*(?:-o\s+pipefail|-\w*o\s+pipefail)",
        "pipefail was only added to POSIX in 2024; older dash and BusyBox reject it",
        "keep pipes simple, or check each stage's output; test on your oldest target",
    ),
    (
        "PX019",
        "medium",
        "code",
        r"\bset\s+(?:-\w*E\b|-o\s+(?:errtrace|functrace|posix))",
        "set -E / errtrace / functrace / -o posix are bash-only",
        "remove them; use trap ... EXIT",
    ),
    ("PX020", "high", "code", CMD + r"printf\s+-v\b", "printf -v is bash-only", "use var=$(printf ...)"),
    ("PX021", "medium", "code", r"\$\(\s*<", "$(< file) is bash/ksh only (sh returns empty)", "use $(cat file)"),
    ("PX022", "medium", "code", r"(?:^|[\s;&|])[A-Za-z_]\w*\+=(?!\()", "+= append is not POSIX", 'write x="${x}more"'),
    (
        "PX023",
        "low",
        "code",
        CMD + r"which\s",
        "which is not POSIX and is missing from minimal images",
        "use command -v name",
    ),
    ("PX024", "low", "code", r"\$\[", "$[ ] arithmetic is obsolete bash syntax", "use $(( ))"),
]

GNUISMS = [
    (
        "GNU001",
        "medium",
        r"\bsed\s+(?:-[A-Za-z]+\s+)*-[A-Za-z]*i(?:\s|$)",
        "sed -i without a suffix is GNU syntax; BSD/macOS sed treats the next word as the suffix",
        "sed -i.bak 's/a/b/' f && rm f.bak, or sed ... f > f.tmp && mv f.tmp f",
    ),
    (
        "GNU001",
        "medium",
        r"\bsed\s+(?:-[A-Za-z]+\s+)*-i\s+''",
        "sed -i '' is BSD syntax; GNU sed reads '' as the script",
        "sed -i.bak ... && rm f.bak works on both",
    ),
    (
        "GNU002",
        "low",
        r"\breadlink\s+-\w*f",
        "readlink -f is not POSIX (missing on macOS before 12.3 and on some BSDs)",
        'dir=$(cd -- "$(dirname -- "$0")" && pwd -P)',
    ),
    (
        "GNU003",
        "medium",
        r"\bdate\s+(?:[^|;&]*\s)?(?:-d\s|--date)",
        "date -d is GNU-only (BSD: date -j -f / -v)",
        "compute with epoch seconds: date -u +%s, or use python3 / perl for date math",
    ),
    (
        "GNU004",
        "medium",
        r"\bgrep\s+(?:-\w+\s+)*-\w*P",
        "grep -P (PCRE) is GNU-only",
        "use grep -E with POSIX classes ([0-9] instead of \\d)",
    ),
    (
        "GNU005",
        "low",
        r"\bxargs\s+(?:-\w+\s+)*(?:-\w*r\b|--no-run-if-empty)",
        "xargs -r is not POSIX",
        "BSD xargs already skips empty input; or guard with [ -s list ]",
    ),
    (
        "GNU006",
        "medium",
        r"\bstat\s+(?:-\w+\s+)*(?:-c\b|--format|--printf)",
        "stat -c is GNU; BSD/macOS uses stat -f with other format letters",
        "use ls -ld, wc -c < file for size, or find -newer for age",
    ),
    (
        "GNU007",
        "medium",
        r"\bfind\b.*\s-printf\b",
        "find -printf is GNU-only",
        "use -exec printf '%s\\n' {} + or -print",
    ),
    (
        "GNU008",
        "low",
        r"\bsort\s+(?:-\w+\s+)*-\w*V",
        "sort -V (version sort) is not POSIX and missing on older macOS",
        "sort -t. -k1,1n -k2,2n -k3,3n for x.y.z",
    ),
    ("GNU009", "low", r"\bbase64\s+(?:-\w+\s+)*-w(?:\d+\b|\s|$)", "base64 -w is GNU-only", "base64 | tr -d '\\n'"),
    (
        "GNU010",
        "low",
        CMD + r"(?:tac|timeout|numfmt|nproc|sha256sum|sha1sum|md5sum)\b",
        "GNU coreutils command not installed on macOS by default",
        "tac: tail -r (BSD) or awk; timeout: perl -e 'alarm shift; exec @ARGV'; nproc: getconf _NPROCESSORS_ONLN; sha256sum: shasum -a 256",
    ),
    (
        "GNU011",
        "medium",
        CMD + r"getopt\s",
        "getopt (no s) differs between GNU and BSD and breaks on spaces",
        "use the getopts builtin or a while/case loop",
    ),
    (
        "GNU012",
        "low",
        r"\b(?:cp|mv|ln|rm|mkdir|ls|grep|sed|sort|cut|head|tail)\s+(?:[^|;&]*\s)?--(?:parents|target-directory|no-target-directory|color|null|line-buffered|in-place|zero-terminated|complement|ignore-case|recursive)\b",
        "GNU long option: BSD tools usually only accept short options",
        "use the short POSIX option, or check the BSD man page",
    ),
]


def detect_shell(text: str, path: str) -> str:
    m = SHEBANG_RE.match(text.split("\n", 1)[0])
    if not m:
        return "unknown"
    prog = os.path.basename(m.group(1))
    if prog == "env" and m.group(2):
        prog = os.path.basename(m.group(2))
    for name in ("bash", "zsh", "ksh", "dash", "ash", "sh"):
        if prog == name or prog.startswith(name):
            return name
    return prog


def arith_commands(raw: str, ctx: str) -> bool:
    """True if the line uses (( )) as a command (not $(( )) arithmetic expansion)."""
    for i in range(len(raw) - 1):
        if raw.startswith("((", i) and ctx[i] == "a" and (i == 0 or raw[i - 1] != "$"):
            return True
    return False


def check_text(text: str, path: str = "<stdin>", assume_sh: bool = False, gnu: bool = True) -> dict:
    shell = detect_shell(text, path)
    sh_mode = assume_sh or shell in SH_LIKE
    lines = scan(text)
    findings = []
    for idx, (raw, ctx) in enumerate(lines):
        if not ctx or set(ctx) <= {"h", "#"}:
            continue
        code = view(raw, ctx)
        exp = view(raw, ctx, "cqd")
        hits = []
        if sh_mode:
            for cid, sev, kind, pattern, msg, fix in BASHISMS:
                if cid == "PX002" and "[[" in code:
                    continue
                target = code if kind == "code" else exp
                if re.search(pattern, target):
                    hits.append((cid, sev, msg, fix))
            if arith_commands(raw, ctx):
                hits.append(
                    ("PX009", "medium", "(( )) as a command is not POSIX", 'use [ $((x > 1)) -eq 1 ] or [ "$x" -gt 1 ]')
                )
        if gnu:
            for cid, sev, pattern, msg, fix in GNUISMS:
                target = raw if cid == "GNU001" and "''" in pattern else code
                if re.search(pattern, target):
                    hits.append((cid, sev, msg, fix))
        near = " ".join(lines[k][0] for k in (idx - 1, idx) if 0 <= k < len(lines))
        disabled = {x.strip() for d in DISABLE_RE.findall(near) for x in d.split(",")}
        seen = set()
        for cid, sev, msg, fix in hits:
            if cid in disabled or cid in seen:
                continue
            seen.add(cid)
            findings.append(
                {"id": cid, "severity": sev, "line": idx + 1, "message": msg, "fix": fix, "snippet": raw.strip()[:160]}
            )
    return {"path": path, "shell": shell, "bashism_checks": sh_mode, "findings": findings}


def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                if not f.is_file() or ".git" in f.parts:
                    continue
                if f.suffix in (".sh", ".bash", ".dash", ".ksh"):
                    files.append(f)
                    continue
                try:
                    head = f.read_bytes()[:64]
                except OSError:
                    continue
                if re.match(rb"#!\s*\S*(?:/|env\s+)(?:ba|da|a|k)?sh\b", head):
                    files.append(f)
        else:
            files.append(path)
    return files


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Find bashisms in POSIX sh scripts and GNU-only command options.")
    p.add_argument("paths", nargs="+", help="script files or directories ('-' reads stdin)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--assume-sh", action="store_true", help="apply bashism checks to bash scripts too (porting)")
    p.add_argument("--no-gnu", action="store_true", help="skip GNU vs BSD/macOS command checks")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    p.add_argument("--ignore", default="", help="comma-separated ids to skip, e.g. PX016,GNU010")
    args = p.parse_args(argv)
    ignore = {x.strip() for x in args.ignore.split(",") if x.strip()}
    results = []
    for path in [None] if args.paths == ["-"] else collect(args.paths):
        try:
            if path is None:
                text, name = sys.stdin.read(), "<stdin>"
            else:
                text, name = path.read_text(encoding="utf-8", errors="replace"), str(path)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        res = check_text(text, name, args.assume_sh, not args.no_gnu)
        res["findings"] = [f for f in res["findings"] if f["id"] not in ignore]
        results.append(res)
    failing = sum(1 for r in results for f in r["findings"] if RANK[f["severity"]] >= RANK[args.fail_on])
    if args.json:
        print(json.dumps({"files": results, "failing": failing}, indent=2))
    else:
        total = 0
        for r in results:
            note = "" if r["bashism_checks"] else " (bash script: bashism checks skipped, use --assume-sh)"
            if not r["findings"]:
                if note:
                    print(f"{r['path']} ({r['shell']}){note}")
                continue
            print(f"{r['path']} ({r['shell']}): {len(r['findings'])} finding(s){note}")
            for f in r["findings"]:
                total += 1
                print(f"  {f['severity'].upper():6} {f['id']} line {f['line']}: {f['message']}")
                print(f"         > {f['snippet']}")
                print(f"         portable: {f['fix']}")
        if not total:
            print(f"OK: {len(results)} file(s), no portability findings")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
