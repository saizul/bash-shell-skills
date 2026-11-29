#!/usr/bin/env python3
"""Lint shell scripts for safety problems: errexit, quoting, rm -rf, cd, curl | sh and more.

Read-only and offline. Uses only the Python standard library. If ShellCheck is
installed, --shellcheck merges its findings too; it is never required.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

SEVERITIES = ["info", "low", "medium", "high"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
SHELL_EXTS = {".sh", ".bash", ".ksh", ".dash"}
SHEBANG_RE = re.compile(r"^#!\s*(\S+)(?:\s+(\S+))?")
HEREDOC_RE = re.compile(r"<<(-?)\s*(\\?)(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\3")
DISABLE_RE = re.compile(r"shell-lint:\s*disable=([A-Z0-9,\s]+)")
DISABLE_FILE_RE = re.compile(r"shell-lint:\s*disable-file=([A-Z0-9,\s]+)")

CHECKS = {
    "SH001": "missing shebang",
    "SH002": "no errexit (set -e)",
    "SH003": "unquoted variable expansion",
    "SH004": "rm -r on a variable path without a guard",
    "SH005": "cd without a failure check",
    "SH006": "backtick command substitution",
    "SH007": "piping a download into a shell",
    "SH008": "eval",
    "SH009": "useless use of cat",
    "SH010": "parsing ls output",
    "SH011": "read without -r",
    "SH012": "predictable /tmp file name",
    "SH013": "world-writable permissions",
    "SH014": "mktemp without a cleanup trap",
    "SH015": "declaration masks command exit status",
    "SH016": "find | xargs without -print0 / -0",
    "SH017": "pipes without pipefail",
    "SH019": "sudo with a shell redirect",
}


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


# --------------------------------------------------------------------------- helpers
def detect_shell(text: str, path: str) -> str:
    first = text.split("\n", 1)[0]
    m = SHEBANG_RE.match(first)
    if m:
        prog = os.path.basename(m.group(1))
        if prog == "env" and m.group(2):
            prog = os.path.basename(m.group(2))
        for name in ("bash", "zsh", "ksh", "dash", "ash", "sh"):
            if prog == name or prog.startswith(name):
                return name
        return prog
    ext = Path(path).suffix.lower()
    return {".bash": "bash", ".ksh": "ksh", ".dash": "dash"}.get(ext, "unknown")


def is_shell_file(path: Path) -> bool:
    if path.suffix.lower() in SHELL_EXTS:
        return True
    try:
        with path.open("rb") as fh:
            head = fh.read(128)
    except OSError:
        return False
    return bool(re.match(rb"#!\s*\S*(?:/|env\s+)(?:ba|z|k|da|a)?sh\b", head))


def command_end(line: str, ctx: str, start: int) -> int:
    """Index of the first ; & | ) in code context after start (or end of line)."""
    for j in range(start, len(line)):
        if ctx[j] == "c" and line[j] in ";&|)":
            return j
        if ctx[j] == "#":
            return j
    return len(line)


def word_start(line: str, ctx: str, pos: int) -> int:
    j = pos
    while j > 0:
        prev = line[j - 1]
        if ctx[j - 1] in "cq" and prev in " \t;&|()<>" and ctx[j - 1] != "q":
            break
        j -= 1
    return j


def spans(code: str, open_tok: str, close_tok: str) -> list[tuple[int, int]]:
    result = []
    start = code.find(open_tok)
    while start != -1:
        end = code.find(close_tok, start + len(open_tok))
        if end == -1:
            result.append((start, len(code)))
            break
        result.append((start, end + len(close_tok)))
        start = code.find(open_tok, end + len(close_tok))
    return result


VAR_AT_RE = re.compile(r"\$(\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*|[0-9@*])")
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
RISKY_CMD_RE = re.compile(r"(?:^|[\s;&|(])(rm|mv|cp|cd|chmod|chown|ln|mkdir|touch|tar|rsync|test|\[)\s")
ERREXIT_RE = re.compile(r"(?:^|[\s;&])set\s+(?:-[A-Za-z]*e[A-Za-z]*\b|-o\s+errexit\b|.*\s-[A-Za-z]*e)")
PIPEFAIL_RE = re.compile(r"(?:^|[\s;&])set\s+.*(-o\s+pipefail|-[A-Za-z]*o\s+pipefail)")
CMD_POS = r"(?:^|[;&|(!{]|\bthen|\bdo|\belse|\bif|\bwhile|\buntil|&&|\|\|)\s*"
SUDO_REDIRECT_RE = re.compile(r"(?<![<>&\d])(\d?)(>>|>\||>)\s*(?![&\s])(\S+)")
UNPRIVILEGED_TARGETS = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/fd/")


def finding(cid: str, severity: str, line: int, message: str, fix: str, snippet: str = "") -> dict:
    return {
        "id": cid,
        "title": CHECKS.get(cid, cid),
        "severity": severity,
        "line": line,
        "message": message,
        "fix": fix,
        "snippet": snippet.strip()[:160],
    }


# --------------------------------------------------------------------------- checks
def lint_text(text: str, path: str = "<stdin>", shell: str | None = None) -> dict:
    shell = shell or detect_shell(text, path)
    lines = scan(text)
    findings: list[dict] = []
    codes = [view(raw, ctx) for raw, ctx in lines]
    expands = [view(raw, ctx, "cqd") for raw, ctx in lines]
    all_code = "\n".join(codes)
    first = text.split("\n", 1)[0]

    file_disabled: set[str] = set()
    for m in DISABLE_FILE_RE.finditer(text):
        file_disabled.update(x.strip() for x in m.group(1).split(","))

    if not first.startswith("#!"):
        if path.endswith((".sh", ".bash")) or path == "<stdin>":
            findings.append(
                finding(
                    "SH001",
                    "low",
                    1,
                    "no shebang: the interpreter depends on how the file is run",
                    "add '#!/usr/bin/env bash' (or '#!/bin/sh' for POSIX sh) as the first line",
                )
            )

    has_errexit = bool(ERREXIT_RE.search(all_code)) or bool(re.match(r"#!.*\s-\w*e", first))
    has_pipefail = bool(PIPEFAIL_RE.search(all_code))
    has_trap = bool(re.search(CMD_POS + r"trap\s", all_code, re.M))
    is_bashlike = shell in ("bash", "ksh", "zsh")
    looks_sourced = not first.startswith("#!") and not path.endswith(".sh")

    if not has_errexit and not looks_sourced and any(c.strip() for c in codes[1:]):
        findings.append(
            finding(
                "SH002",
                "medium",
                1,
                "the script keeps running after a failing command",
                "add 'set -euo pipefail' (bash) or 'set -eu' (sh) after the shebang; handle expected failures "
                "explicitly with '|| true' or 'if'",
            )
        )
    uses_pipes = any(re.search(r"[^|]\|[^|]", c) for c in codes)
    if is_bashlike and has_errexit and not has_pipefail and uses_pipes:
        findings.append(
            finding(
                "SH017",
                "low",
                1,
                "with set -e but no pipefail, 'curl ... | tar x' succeeds even when curl fails",
                "use 'set -euo pipefail'",
            )
        )

    uses_mktemp = False
    for idx, ((raw, ctx), code, exp) in enumerate(zip(lines, codes, expands)):
        lineno = idx + 1
        if not ctx or set(ctx) <= {"h", "#"}:
            continue

        # SH003 unquoted expansions
        if shell != "zsh":
            safe = spans(code, "[[", "]]")
            for_in = re.search(r"\bfor\s+\w+\s+in\b", code)
            case_m = re.search(r"\bcase\s+", code)
            reported = False
            for m in VAR_AT_RE.finditer(raw):
                pos = m.start()
                if ctx[pos] != "c" or reported:
                    continue
                tok = m.group(1)
                if tok.startswith("{#") or tok in ("?", "#", "$", "!", "-"):
                    continue
                if any(a <= pos < b for a, b in safe):
                    continue
                if case_m and case_m.end() <= pos and not code[case_m.end() : pos].strip():
                    continue
                ws = word_start(raw, ctx, pos)
                word = raw[ws:pos]
                if ASSIGN_RE.match(word):
                    continue
                before = code[:ws].rstrip()
                if before.endswith("<<<"):
                    continue
                name = m.group(0)
                if for_in and for_in.end() <= pos:
                    sev = "low"
                    msg = f"{name} is split on spaces and glob-expanded in 'for ... in'"
                    fix = 'loop over an array (bash: for x in "${arr[@]}") or quote it if it is one item'
                elif tok in ("@", "*"):
                    sev = "medium"
                    msg = f"unquoted {name} splits arguments that contain spaces"
                    fix = 'use "$@" to pass arguments through unchanged'
                else:
                    sev = "medium" if RISKY_CMD_RE.search(code) else "low"
                    msg = f"{name} is unquoted: values with spaces or * break into several words or globs"
                    fix = f'quote it: "{name}"'
                findings.append(finding("SH003", sev, lineno, msg, fix, raw))
                reported = True

        # SH004 rm -r with variable path
        for m in re.finditer(CMD_POS + r"(?:sudo\s+)?rm\s", code):
            end = command_end(raw, ctx, m.end())
            segment = raw[m.end() : end]
            try:
                args = shlex.split(segment, comments=False, posix=True)
            except ValueError:
                args = segment.split()
            flags = [a for a in args if a.startswith("-") and a != "--"]
            recursive = any(("r" in f.lower() and not f.startswith("--")) or f == "--recursive" for f in flags)
            if not recursive:
                continue
            paths = [a for a in args if not a.startswith("-")]
            for p in paths:
                vm = re.match(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)(:?[?])?", p)
                if not vm:
                    continue
                if vm.group(2):
                    continue
                var = vm.group(1)
                window = "\n".join(lines[k][0] for k in range(max(0, idx - 3), idx + 1))
                guarded = re.search(rf"\$\{{{var}:\?|-[nzd]\s+\"?\$\{{?{var}\b|\[\[\s+-[nzd]\s+\$\{{?{var}\b", window)
                sev = "low" if guarded else "high"
                findings.append(
                    finding(
                        "SH004",
                        sev,
                        lineno,
                        f"rm -r on '{p}': if ${var} is empty or unset this deletes from / or the current directory",
                        f'use "${{{var}:?}}" (aborts when empty), e.g. rm -rf -- "${{{var}:?}}/"*, and set -u',
                        raw,
                    )
                )
                break

        # SH005 cd unchecked
        if not has_errexit:
            for m in re.finditer(CMD_POS + r"cd(\s|$)", code):
                end = command_end(raw, ctx, m.end())
                rest = code[end:]
                if rest.lstrip().startswith(("||", "&&")):
                    continue
                if code[: m.start()].rstrip().endswith(("&&", "||")) and rest.lstrip().startswith("&&"):
                    continue
                findings.append(
                    finding(
                        "SH005",
                        "medium",
                        lineno,
                        "if cd fails, the following commands run in the wrong directory",
                        "use 'cd \"$dir\" || exit 1' (or set -e)",
                        raw,
                    )
                )
                break

        # SH006 backticks
        if any(raw[j] == "`" and ctx[j] == "c" for j in range(len(raw))):
            findings.append(
                finding(
                    "SH006",
                    "low",
                    lineno,
                    "backticks nest badly and mangle backslashes",
                    "use $(command) instead",
                    raw,
                )
            )

        # SH007 curl | sh
        if re.search(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+(-\S+\s+)*)?(env\s+)?(ba|z|da|k)?sh\b", code) or re.search(
            r"\b(ba|z)?sh\s+(-c\s+)?[\"']?(\$\(|<\()\s*(curl|wget)\b", exp
        ):
            findings.append(
                finding(
                    "SH007",
                    "high",
                    lineno,
                    "runs code downloaded from the network without review or checksum; a cut-off download runs half "
                    "a script",
                    "download to a file, verify a pinned checksum or signature, then run it",
                    raw,
                )
            )

        # SH008 eval
        if re.search(CMD_POS + r"eval\s", code):
            findings.append(
                finding(
                    "SH008",
                    "medium",
                    lineno,
                    "eval re-parses data as code: any $ ; ` in the value runs as commands",
                    "use arrays (bash), case statements or printf -v instead of eval",
                    raw,
                )
            )

        # SH009 useless cat
        if re.search(
            r"\bcat\s+([^\s|;&<>-][^\s|;&<>]*)\s*\|\s*(grep|awk|sed|head|tail|wc|cut|sort|tr|uniq|while)\b",
            code,
        ):
            findings.append(
                finding(
                    "SH009",
                    "info",
                    lineno,
                    "cat of a single file into a pipe adds a process",
                    "pass the file directly (grep x file) or redirect (< file)",
                    raw,
                )
            )

        # SH010 parsing ls
        if re.search(r"(\$\(|`)\s*ls\b", code) or re.search(
            r"(?:^|[\s;&|(])ls\b[^|;&]*\|\s*(while|grep|xargs|awk|sed|for|head|tail)\b", code
        ):
            findings.append(
                finding(
                    "SH010",
                    "medium",
                    lineno,
                    "ls output breaks on names with spaces, newlines or leading dashes",
                    'use a glob (for f in ./*.log; do [ -e "$f" ] || continue; ...) or find -print0 | xargs -0',
                    raw,
                )
            )

        # SH011 read without -r
        for m in re.finditer(CMD_POS + r"read\b((?:\s+-\w+(?:\s+\S+)?)*)", code):
            opts = re.findall(r"-(\w+)", m.group(1) or "")
            if not any("r" in o for o in opts):
                findings.append(
                    finding(
                        "SH011",
                        "low",
                        lineno,
                        "read without -r treats backslashes as escapes",
                        "use read -r (and IFS= read -r line to keep leading spaces)",
                        raw,
                    )
                )
                break

        # SH012 predictable /tmp names
        if "mktemp" in code:
            uses_mktemp = True
        elif re.search(r"(?<![\w$:{-])/tmp/[A-Za-z0-9_.-]+", exp) and not re.search(r"\$\{TMPDIR:-/tmp\}", exp):
            findings.append(
                finding(
                    "SH012",
                    "medium",
                    lineno,
                    "a fixed /tmp path can collide between runs and be pre-created as a symlink by another user",
                    "use tmp=$(mktemp) or tmpdir=$(mktemp -d) and trap 'rm -rf -- \"$tmpdir\"' EXIT",
                    raw,
                )
            )

        # SH013 chmod 777
        if re.search(r"\bchmod\s+(-\w+\s+)*(0?777|a\+rwx|o\+w|[ugoa]*\+w*o\b)", code):
            findings.append(
                finding(
                    "SH013",
                    "medium",
                    lineno,
                    "world-writable files or directories let any local user change them",
                    "grant only what is needed (755 for dirs, 644 for files, or group permissions)",
                    raw,
                )
            )

        # SH015 local x=$(cmd)
        if is_bashlike and re.search(r"\b(local|export|declare|readonly|typeset)\s+(-\w+\s+)*\w+=\"?\$\(", code):
            findings.append(
                finding(
                    "SH015",
                    "low",
                    lineno,
                    "'local x=$(cmd)' returns the status of local, so set -e and $? miss a failing cmd",
                    "declare first, then assign: local x; x=$(cmd)",
                    raw,
                )
            )

        # SH016 find | xargs
        if re.search(r"\bfind\b.*\|\s*xargs\b", code) and "-print0" not in code and "-0" not in code:
            findings.append(
                finding(
                    "SH016",
                    "low",
                    lineno,
                    "file names with spaces or newlines are split by xargs",
                    "use find ... -print0 | xargs -0 ..., or find ... -exec cmd {} +",
                    raw,
                )
            )

        # SH019 sudo cmd > file: the shell opens the file before sudo runs
        for m in re.finditer(CMD_POS + r"sudo\s", code):
            end = command_end(raw, ctx, m.end())
            rm_ = SUDO_REDIRECT_RE.search(code, m.end(), end)
            if not rm_:
                continue
            target = raw[rm_.start(3) :].split()[0] if raw[rm_.start(3) :].split() else rm_.group(3)
            if target.startswith(UNPRIVILEGED_TARGETS):
                continue
            op = rm_.group(1) + rm_.group(2)
            tee = "sudo tee -a" if rm_.group(2) == ">>" else "sudo tee"
            findings.append(
                finding(
                    "SH019",
                    "medium",
                    lineno,
                    f"'{op} {target}' is opened by your shell as the current user, not by sudo: it fails with "
                    "'Permission denied' on root-owned files (or creates the file as the wrong user)",
                    f"pipe into {tee} instead, e.g. cmd | {tee} {target} >/dev/null, or run the whole "
                    f"command in a root shell: sudo sh -c 'cmd {op} {target}'",
                    raw,
                )
            )
            break

    if uses_mktemp and not has_trap:
        line_no = next((i + 1 for i, c in enumerate(codes) if "mktemp" in c), 1)
        findings.append(
            finding(
                "SH014",
                "low",
                line_no,
                "temporary files are left behind when the script fails or is interrupted",
                "add trap 'rm -rf -- \"$tmpdir\"' EXIT right after mktemp",
            )
        )

    # inline suppressions
    kept = []
    for f in findings:
        if f["id"] in file_disabled:
            continue
        idx = f["line"] - 1
        near = " ".join(lines[k][0] for k in (idx - 1, idx) if 0 <= k < len(lines))
        dm = DISABLE_RE.findall(near)
        if any(f["id"] in [x.strip() for x in d.split(",")] for d in dm):
            continue
        kept.append(f)
    kept.sort(key=lambda f: (f["line"], -RANK[f["severity"]], f["id"]))
    return {"path": path, "shell": shell, "findings": kept}


# --------------------------------------------------------------------------- shellcheck
SC_SEVERITY = {"error": "high", "warning": "medium", "info": "low", "style": "info"}


def run_shellcheck(path: str, exe: str | None = None) -> list[dict] | None:
    """Return ShellCheck findings mapped to our format, or None if it is not installed."""
    exe = exe or shutil.which("shellcheck")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "-f", "json", path], capture_output=True, text=True, timeout=60, check=False)
        items = json.loads(proc.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    out = []
    for it in items:
        out.append(
            {
                "id": f"SC{it.get('code')}",
                "title": "shellcheck",
                "severity": SC_SEVERITY.get(it.get("level", "info"), "low"),
                "line": it.get("line", 0),
                "message": it.get("message", ""),
                "fix": f"https://www.shellcheck.net/wiki/SC{it.get('code')}",
                "snippet": "",
            }
        )
    return out


# --------------------------------------------------------------------------- CLI
def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                if f.is_file() and not any(part in (".git", "node_modules") for part in f.parts) and is_shell_file(f):
                    files.append(f)
        else:
            files.append(path)
    return files


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Lint shell scripts for safety problems (read-only, offline).",
        epilog="Checks: " + ", ".join(f"{k} {v}" for k, v in CHECKS.items()),
    )
    p.add_argument("paths", nargs="+", help="script files or directories ('-' reads stdin)")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    p.add_argument("--min-severity", choices=SEVERITIES, default="info", help="hide findings below this")
    p.add_argument("--ignore", default="", help="comma-separated check ids to skip, e.g. SH006,SH009")
    p.add_argument("--shell", help="override the detected shell (bash, sh, dash, ksh, zsh)")
    p.add_argument(
        "--shellcheck", action="store_true", help="also run ShellCheck if it is installed (skipped with a note if not)"
    )
    args = p.parse_args(argv)
    ignore = {x.strip() for x in args.ignore.split(",") if x.strip()}

    results = []
    sc_status = "off"
    for path in [None] if args.paths == ["-"] else collect(args.paths):
        try:
            if path is None:
                text, name = sys.stdin.read(), "<stdin>"
            else:
                text, name = path.read_text(encoding="utf-8", errors="replace"), str(path)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        res = lint_text(text, name, args.shell)
        if args.shellcheck and path is not None:
            sc = run_shellcheck(name)
            if sc is None:
                sc_status = "not installed"
            else:
                sc_status = "used"
                res["findings"] += sc
        res["findings"] = [
            f for f in res["findings"] if f["id"] not in ignore and RANK[f["severity"]] >= RANK[args.min_severity]
        ]
        results.append(res)
    if args.shellcheck and sc_status == "not installed":
        print("note: shellcheck not installed; built-in checks only", file=sys.stderr)

    failing = sum(1 for r in results for f in r["findings"] if RANK[f["severity"]] >= RANK[args.fail_on])
    if args.json:
        print(json.dumps({"files": results, "shellcheck": sc_status, "failing": failing}, indent=2))
    else:
        total = 0
        for r in results:
            if not r["findings"]:
                continue
            counts = {s: sum(1 for f in r["findings"] if f["severity"] == s) for s in reversed(SEVERITIES)}
            summary = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
            print(f"{r['path']} ({r['shell']}): {summary}")
            for f in r["findings"]:
                total += 1
                print(f"  {f['severity'].upper():6} {f['id']} line {f['line']}: {f['message']}")
                if f["snippet"]:
                    print(f"         > {f['snippet']}")
                print(f"         fix: {f['fix']}")
        if not total:
            print(f"OK: {len(results)} file(s), no findings")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
