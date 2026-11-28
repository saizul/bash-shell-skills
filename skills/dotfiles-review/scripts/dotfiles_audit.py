#!/usr/bin/env python3
"""Review shell startup files (.bashrc, .zshrc, .profile, ...) for security, breakage and slow startup.

Finds literal secrets (never printed), unsafe PATH entries, curl | sh, output that breaks
scp/rsync, set -e in interactive shells, slow init lines, missing sourced files,
dangerous aliases, permissive umask, writable rc files and bash/zsh/sh mix-ups.
Read-only and offline, Python standard library only. Nothing is executed.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

SEVERITIES = ["info", "low", "medium", "high"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
KNOWN_FILES = {
    ".bashrc": "bash",
    ".bash_profile": "bash",
    ".bash_login": "bash",
    ".bash_aliases": "bash",
    ".bash_logout": "bash",
    ".profile": "sh",
    ".zshrc": "zsh",
    ".zshenv": "zsh",
    ".zprofile": "zsh",
    ".zlogin": "zsh",
    ".aliases": "sh",
    ".exports": "sh",
}
# Files read by non-interactive shells too (scp, rsync, ssh host cmd): output there breaks them.
NONINTERACTIVE = {".bashrc", ".zshenv"}
SECRET_NAME_RE = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|ACCESS_KEY|PRIVATE_KEY|CREDENTIALS?)"
    r"[A-Za-z0-9_]*)=(.*)$",
    re.I,
)
TOKEN_PATTERNS = [
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    ("AWS access key id", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("OpenAI-style key", r"\bsk-[A-Za-z0-9_-]{32,}"),
    ("Stripe live key", r"\b[rs]k_live_[A-Za-z0-9]{20,}"),
]
GUARD_RE = re.compile(
    r"case\s+\"?\$-\"?\s+in|\[\[?\s+\"?\$-\"?\s+[!=]=\s+\*i\*|\[\s+-z\s+\"?\$PS1\"?\s+\]|\[\[\s+-o\s+interactive|"
    r"\[\[\s+!\s+-o\s+interactive|-n\s+\"?\$PS1\"?|\[\s+-t\s+[01]\s+\]"
)
OUTPUT_RE = re.compile(r"^\s*(?:echo|printf|fortune|neofetch|fastfetch|screenfetch|cowsay|figlet|lolcat|motd)\b")
SLOW_PATTERNS = [
    (r"eval\s+\"?\$\(\s*(?:\S+/)?(pyenv|rbenv|nodenv|jenv|goenv|direnv|starship|zoxide|fnm|mise|rtx|thefuck|"
     r"oh-my-posh|atuin)\b", "runs '{0}' on every shell start", "cache the output to a file and source it, or lazy-load"),
    (r"\$\(\s*brew\s+--prefix", "'brew --prefix' starts Ruby (~0.1-0.5 s) each time", "hard-code /opt/homebrew or /usr/local"),
    (r"(?:source|\.)\s+\S*nvm\.sh(?!.*--no-use)", "loading nvm.sh costs 0.2-1 s",
     "source it with --no-use and lazy-load node, or use fnm/volta"),
    (r"conda\s+shell\.\w+\s+hook|>>> conda initialize", "the conda init block is slow",
     "run 'conda config --set auto_activate_base false' or lazy-load conda"),
    (r"(?:^\s*|[;&|]\s*)compinit\b(?!\s+-\w*C)", "compinit without -C checks every completion file", "call compinit once; use 'compinit -C' with a daily cache check"),
]  # fmt: skip
SH_BASHISMS = re.compile(r"\[\[|(?:^|[\s;&|])source\s|(?:^|\s)shopt\s|(?:^|[\s;])function\s+\w|\w+=\(|<<<|&>")


def strip_comment(line: str) -> str:
    out, quote, prev = [], None, " "
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(line):
                out.append(line[i : i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and prev in " \t;|&(":
            break
        out.append(ch)
        prev = ch
        i += 1
    return "".join(out)


def _literal_secret(m: re.Match) -> bool:
    """True when NAME=value assigns a literal (not a command, variable or file path)."""
    name, value = m.group(1).upper(), m.group(2).strip().strip("\"'")
    if name.endswith(("_FILE", "_PATH", "_DIR", "_CMD", "_COMMAND", "_URL", "_HELPER", "_ID")):
        return False
    return len(value) >= 6 and not value.startswith(("$", "`", "/", "~", "./"))


def finding(path: str, cid: str, sev: str, line: int, msg: str, fix: str) -> dict:
    return {"file": path, "id": cid, "severity": sev, "line": line, "message": msg, "fix": fix}


def expand_path(p: str, home: Path) -> Path:
    p = p.strip("\"'")
    p = re.sub(r"^(~|\$HOME|\$\{HOME\})(?=/|$)", str(home), p)
    return Path(p)


def audit_file(path: Path, text: str, shell: str, home: Path, check_paths: bool = True) -> list[dict]:
    name = path.name
    sp = str(path)
    findings: list[dict] = []
    lines = text.splitlines()
    guard_line = None
    depth = 0
    path_entries: dict[str, int] = {}
    for n, raw in enumerate(lines, 1):
        code = strip_comment(raw)
        stripped = code.strip()
        m = SECRET_NAME_RE.match(code)
        if not m or not _literal_secret(m):
            for label, pattern in TOKEN_PATTERNS:  # also in comments: a commented-out key still leaks
                if re.search(pattern, raw):
                    findings.append(
                        finding(
                            sp, "DF001", "high", n, f"looks like a {label} (value not shown)", "rotate it and remove it"
                        )
                    )
                    break
        if not stripped:
            continue
        if guard_line is None and GUARD_RE.search(code):
            guard_line = n

        # DF001 secrets (values never printed)
        if m and _literal_secret(m):
            value = m.group(2).strip().strip("\"'")
            findings.append(
                finding(
                    sp,
                    "DF001",
                    "high",
                    n,
                    f"{m.group(1)} is set to a literal value ({len(value)} chars, not shown)",
                    'rotate it, then load it at runtime: export X="$(security find-generic-password -w -s x)" '
                    "(macOS), pass/op/secret-tool, or a chmod 600 file outside any git repo",
                )
            )

        # DF002/DF003/DF017 PATH
        pm = re.match(r"^\s*(?:export\s+)?PATH=(.*)$", code)
        if pm:
            value = pm.group(1).strip().strip("\"'")
            entries = value.split(":")
            bad = [e for e in entries if e in ("", ".") or (e and not e.startswith(("/", "$", "~")))]
            if bad:
                shown = ", ".join(repr(e) if e else "an empty entry" for e in bad)
                findings.append(
                    finding(
                        sp,
                        "DF002",
                        "high",
                        n,
                        f"PATH contains {shown}: commands are looked up in the current directory",
                        "remove empty (::, leading or trailing :) and relative entries",
                    )
                )
            for e in entries:
                if e and not e.startswith("$"):
                    if e in path_entries:
                        findings.append(
                            finding(
                                sp,
                                "DF003",
                                "low",
                                n,
                                f"{e} is added to PATH again (first on line {path_entries[e]})",
                                'add it once; guard with case ":$PATH:" in *":$dir:"*) ;; *) PATH=$dir:$PATH ;; esac',
                            )
                        )
                    else:
                        path_entries[e] = n
            if "$PATH" not in value and "${PATH" not in value and "/usr/bin" not in value:
                findings.append(
                    finding(
                        sp,
                        "DF017",
                        "medium",
                        n,
                        "PATH is replaced without $PATH or /usr/bin: system commands disappear",
                        'prepend instead: export PATH="$HOME/.local/bin:$PATH"',
                    )
                )

        # DF004 curl | sh
        if re.search(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b", code) or re.search(
            r"(source|\.)\s+<\(\s*(curl|wget)", code
        ):
            findings.append(
                finding(
                    sp,
                    "DF004",
                    "high",
                    n,
                    "downloads and runs remote code on every shell start",
                    "install once, pin a version and source the local file",
                )
            )

        # function/brace depth (rough) for top-level detection
        braces = re.sub(r"\$\{[^}]*\}", "", code)
        is_top = depth == 0

        # DF005 output in files read by non-interactive shells
        if name in NONINTERACTIVE and is_top and OUTPUT_RE.match(code) and (guard_line is None or guard_line > n):
            findings.append(
                finding(
                    sp,
                    "DF005",
                    "medium",
                    n,
                    f"prints output in {name}, which non-interactive shells read: scp, rsync and sftp break",
                    "put it after an interactive guard: case $- in *i*) ;; *) return ;; esac (bash), "
                    "or move it to .zshrc (zsh)",
                )
            )

        # DF006 set -e / -u in interactive files
        if re.match(r"^\s*set\s+(-\w*[eu]\w*\b|-o\s+(errexit|nounset))", code) and is_top:
            findings.append(
                finding(
                    sp,
                    "DF006",
                    "medium",
                    n,
                    "set -e / -u in a startup file: one failing command or unset variable closes the terminal",
                    "remove it; use strict mode only inside scripts",
                )
            )

        # DF007 slow startup
        for pattern, msg, fix in SLOW_PATTERNS:
            sm = re.search(pattern, code)
            if sm:
                label = msg.format(sm.group(1)) if "{0}" in msg else msg
                findings.append(finding(sp, "DF007", "info", n, f"slow startup: {label}", fix))
                break

        # DF008 sourcing a missing file
        sm = re.match(r"^\s*(?:source|\.)\s+(\S+)", code)
        if check_paths and sm and is_top:
            target = sm.group(1)
            if re.match(r"^[\"']?(~|\$HOME|\$\{HOME\}|/)", target) and "$(" not in target:
                resolved = expand_path(target, home)
                guarded = re.search(r"\[\[?\s+-[fres]\s|&&\s*(source|\.)\s|\|\|\s*true", code) or (
                    n > 1 and re.search(r"\b(if|\[\[?)\s.*-[fres]\s", lines[n - 2])
                )
                if "$" not in str(resolved) and not resolved.exists() and not guarded:
                    findings.append(
                        finding(
                            sp,
                            "DF008",
                            "low",
                            n,
                            f"sources {target}, which does not exist: every shell start prints an error",
                            f"guard it: [ -r {target} ] && . {target}, or remove the line",
                        )
                    )

        # DF009 dangerous aliases
        am = re.match(r"^\s*alias\s+(rm|cp|mv|ln|chmod|chown)=['\"]?\s*\S+\s+([^'\"]*)", code)
        if am and re.search(r"(?:^|\s)-\w*f", am.group(2)):
            findings.append(
                finding(
                    sp,
                    "DF009",
                    "medium",
                    n,
                    f"alias {am.group(1)} adds -f: no prompts and no 'are you sure' anywhere",
                    f"remove it, or use the safer {am.group(1)} -i; use 'trash' for deletes",
                )
            )

        # DF010 permissive umask
        if re.match(r"^\s*umask\s+0+\s*$", code):
            findings.append(
                finding(sp, "DF010", "medium", n, "umask 000 makes new files world-writable", "use umask 022 or 027")
            )

        # DF011 password piped into sudo
        if re.search(r"\becho\s+\S+.*\|\s*sudo\s+(-\w*\s+)*-S\b", code):
            findings.append(
                finding(
                    sp,
                    "DF011",
                    "high",
                    n,
                    "a password is piped into sudo -S (stored in the file and shell history)",
                    "remove it and rotate the password; use sudoers NOPASSWD for the specific command if needed",
                )
            )

        # DF013 preload injection
        if re.match(r"^\s*(?:export\s+)?(LD_PRELOAD|DYLD_INSERT_LIBRARIES|LD_LIBRARY_PATH|DYLD_LIBRARY_PATH)=", code):
            findings.append(
                finding(
                    sp,
                    "DF013",
                    "medium",
                    n,
                    "a global loader variable changes how every program loads libraries",
                    "set it only for the one command that needs it: VAR=... cmd",
                )
            )

        # DF014 wrong-shell syntax
        if shell == "sh" and SH_BASHISMS.search(code):
            findings.append(
                finding(
                    sp,
                    "DF014",
                    "medium",
                    n,
                    f"bash/zsh syntax in {name}, which /bin/sh (dash) also reads at login",
                    "keep .profile POSIX; move bash-only lines to .bashrc",
                )
            )
        elif shell == "zsh" and re.match(r"^\s*(shopt|complete\s+-F)\b", code) and "bashcompinit" not in text:
            findings.append(
                finding(sp, "DF014", "low", n, "bash builtin in a zsh file", "use setopt / compdef for zsh")
            )
        elif shell == "bash" and re.match(r"^\s*(setopt|unsetopt|autoload|zstyle|bindkey\s+-v)\b", code):
            findings.append(finding(sp, "DF014", "low", n, "zsh builtin in a bash file", "use shopt / bind for bash"))

        depth = max(0, depth + braces.count("{") - braces.count("}"))
    return findings


def audit(paths: list[Path], home: Path, shell: str | None = None, check_perms: bool = True, check_paths=True):
    findings: list[dict] = []
    scanned = []
    names = {p.name for p in paths}
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise SystemExit(f"error: {exc}") from exc
        sh = shell or KNOWN_FILES.get(path.name) or ("zsh" if "zsh" in path.name else "bash")
        scanned.append({"file": str(path), "shell": sh, "lines": text.count("\n")})
        findings += audit_file(path, text, sh, home, check_paths)
        if check_perms:
            mode = path.stat().st_mode
            if mode & (stat.S_IWGRP | stat.S_IWOTH):
                findings.append(
                    finding(
                        str(path),
                        "DF012",
                        "high",
                        0,
                        f"file is writable by group/others ({stat.filemode(mode)}): they can run code as you",
                        f"chmod go-w {path}",
                    )
                )
        if (
            path.name == ".bash_profile"
            and ".bashrc" in names
            and not re.search(r"\.bashrc", "\n".join(strip_comment(x) for x in text.splitlines()))
        ):
            findings.append(
                finding(
                    str(path),
                    "DF015",
                    "info",
                    0,
                    ".bash_profile does not source .bashrc: login shells (macOS Terminal, ssh) miss your aliases",
                    "add: [ -r ~/.bashrc ] && . ~/.bashrc",
                )
            )
    findings.sort(key=lambda f: (f["file"], f["line"], -RANK[f["severity"]]))
    return scanned, findings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Review shell startup files (read-only; secrets are never printed).")
    p.add_argument("files", nargs="*", help="files to review, e.g. ~/.bashrc ~/.zshrc")
    p.add_argument("--home", type=Path, help="review the known startup files in this directory (and resolve ~)")
    p.add_argument("--shell", choices=["bash", "zsh", "sh"], help="treat all files as this shell")
    p.add_argument("--no-perms", action="store_true", help="skip the file permission check")
    p.add_argument("--no-path-check", action="store_true", help="do not check that sourced files exist")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    home = (args.home or Path.home()).expanduser()
    paths = [Path(f).expanduser() for f in args.files]
    if args.home:
        if not args.home.is_dir():
            print(f"error: {args.home} is not a directory", file=sys.stderr)
            return 2
        paths += [args.home / n for n in KNOWN_FILES if (args.home / n).is_file()]
    if not paths:
        print("error: give files or --home DIR", file=sys.stderr)
        return 2
    missing = [str(x) for x in paths if not x.is_file()]
    if missing:
        print(f"error: not a file: {', '.join(missing)}", file=sys.stderr)
        return 2
    seen, unique = set(), []
    for x in paths:
        key = os.path.realpath(x)
        if key not in seen:
            seen.add(key)
            unique.append(x)
    scanned, findings = audit(unique, home, args.shell, not args.no_perms, not args.no_path_check)
    failing = sum(1 for f in findings if RANK[f["severity"]] >= RANK[args.fail_on])
    if args.json:
        print(json.dumps({"files": scanned, "findings": findings, "failing": failing}, indent=2))
    else:
        print("reviewed: " + ", ".join(f"{s['file']} ({s['shell']})" for s in scanned))
        for f in findings:
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"  {f['severity'].upper():6} {f['id']} {loc}: {f['message']}\n         fix: {f['fix']}")
        if not findings:
            print("OK: no findings")
        else:
            print(f"\n{len(findings)} finding(s), {failing} at or above {args.fail_on}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
