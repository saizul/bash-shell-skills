#!/usr/bin/env python3
"""Lint Makefiles and justfiles: tabs, .PHONY, per-line shells, $ escaping, bash-in-sh, rm -rf, curl | sh.

The file type is detected from the name (Makefile, GNUmakefile, *.mk, justfile,
.justfile, *.just) or forced with --type. Read-only and offline: nothing is run.
Python standard library only.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SEVERITIES = ["info", "low", "medium", "high"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
COMMON_PHONY = {
    "all", "build", "check", "clean", "deploy", "dev", "dist", "docs", "down", "fmt", "format", "help", "install",
    "lint", "release", "run", "serve", "setup", "start", "stop", "test", "tests", "typecheck", "up", "update",
    "uninstall", "watch", "ci", "coverage", "bench", "publish", "push", "image", "docker", "migrate", "deps",
}  # fmt: skip
DESTRUCTIVE = {"clean", "deploy", "release", "publish", "push", "install", "uninstall", "migrate", "destroy", "reset"}
BASH_SYNTAX = re.compile(
    r"\[\[|(?:^|[\s;&|@-])source\s|pipefail|<<<|<\(|&>|\$'|(?<![$\w{])\{\w+,\w+[\w,]*\}|\bdeclare\b|\bshopt\b|"
    r"\becho\s+-e\b"
)
CURL_SH = re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b")
MAKE_RULE = re.compile(r"^([^\s#=:][^#=:]*?)\s*(::?)(?!=)(.*)$")
MAKE_ASSIGN = re.compile(r"^\s*(?:override\s+|export\s+)?(\.?[A-Za-z_][A-Za-z0-9_.-]*)\s*([:?+!]?=|::=)\s*(.*)$")
JUST_RECIPE = re.compile(r"^@?([A-Za-z_][A-Za-z0-9_-]*)((?:\s+[^:=]*)?)\s*:(?!=)(.*)$")


def finding(cid: str, sev: str, line: int, msg: str, fix: str, snippet: str = "") -> dict:
    return {"id": cid, "severity": sev, "line": line, "message": msg, "fix": fix, "snippet": snippet.strip()[:160]}


def detect_type(path: str) -> str:
    name = Path(path).name.lower()
    if name in ("justfile", ".justfile") or name.endswith(".just"):
        return "just"
    return "make"


# --------------------------------------------------------------------------- Makefile
def lint_make(text: str) -> list[dict]:
    findings: list[dict] = []
    lines = text.splitlines()
    phony: set[str] = set()
    targets: dict[str, int] = {}
    recipes: dict[str, list[tuple[int, str]]] = {}
    shell_bash = False
    shellflags = ""
    oneshell = delete_on_error = False
    recipe_prefix = "\t"
    current: list[str] | None = None
    first_target = None
    in_define = False
    prev_continues = False

    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        continues = line.endswith("\\")
        if in_define:
            if re.match(r"^\s*endef\b", line):
                in_define = False
            prev_continues = continues
            continue
        if re.match(r"^\s*define\s", line):
            in_define = True
            continue
        if current is not None and line.startswith(recipe_prefix):
            recipes.setdefault(current[0], []).append((n, line[len(recipe_prefix) :]))
            prev_continues = continues
            continue
        if prev_continues:
            prev_continues = continues
            continue
        prev_continues = continues
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if current is not None and line.startswith(" ") and recipe_prefix == "\t":
            if re.match(r"^\s+(ifn?eq|ifn?def|else|endif)\b", line):
                continue
            findings.append(
                finding(
                    "MK001",
                    "high",
                    n,
                    "recipe line starts with spaces: make stops with 'missing separator'",
                    "indent recipe lines with a TAB (or set .RECIPEPREFIX)",
                    line,
                )
            )
            continue
        if re.match(r"^(ifn?eq|ifn?def|else|endif|include|-include|sinclude|vpath|unexport)\b", stripped):
            continue
        am = MAKE_ASSIGN.match(line)
        rm_ = MAKE_RULE.match(line)
        if am and (not rm_ or ("=" in line and line.index("=") < line.index(":") + 2)):
            name, op, value = am.groups()
            if name == "SHELL" and "bash" in value:
                shell_bash = True
            elif name == ".SHELLFLAGS":
                shellflags = value
            elif name == ".RECIPEPREFIX":
                recipe_prefix = value[:1] or "\t"
            elif name == ".DEFAULT_GOAL":
                first_target = value.strip()
            if op == "=" and "$(shell" in value:
                findings.append(
                    finding(
                        "MK015",
                        "low",
                        n,
                        f"{name} = $(shell ...) re-runs the command every time {name} is used",
                        f"use {name} := $(shell ...) to run it once",
                        line,
                    )
                )
            current = None
            continue
        if rm_:
            names_part, _, rest = rm_.groups()
            names = names_part.split()
            if re.search(r"(?<![:?+!])=", rest.split(";")[0]) and not rest.lstrip().startswith("="):
                current = None  # target-specific variable
                continue
            if names == [".PHONY"]:
                phony.update(rest.split())
                current = None
                continue
            if names == [".ONESHELL"]:
                oneshell = True
                current = None
                continue
            if names == [".DELETE_ON_ERROR"]:
                delete_on_error = True
                current = None
                continue
            if names and names[0].startswith("."):
                current = None
                continue
            for t in names:
                targets.setdefault(t, n)
                if first_target is None and "%" not in t:
                    first_target = t
            current = names
            if ";" in rest:
                inline = rest.split(";", 1)[1]
                recipes.setdefault(names[0], []).append((n, inline))
            continue
        current = None

    # per-target checks
    for t, line_no in targets.items():
        if t in COMMON_PHONY and t not in phony:
            findings.append(
                finding(
                    "MK002",
                    "medium",
                    line_no,
                    f"'{t}' is not declared .PHONY: a file or directory named {t} makes it silently do nothing",
                    f".PHONY: {t}",
                )
            )
    if first_target in DESTRUCTIVE:
        findings.append(
            finding(
                "MK008",
                "medium",
                targets.get(first_target, 1),
                f"the default goal (plain 'make') is '{first_target}'",
                "put a harmless 'help' or 'all' target first, or set .DEFAULT_GOAL := help",
            )
        )
    if targets and "help" not in targets:
        findings.append(
            finding(
                "MK008",
                "info",
                1,
                "no 'help' target",
                "add: help: ## show targets / @grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | ...",
            )
        )
    file_targets = [t for t in targets if t not in phony and t not in COMMON_PHONY and ("." in t or "/" in t)]
    if file_targets and not delete_on_error:
        findings.append(
            finding(
                "MK007",
                "info",
                targets[file_targets[0]],
                "no .DELETE_ON_ERROR: a failed recipe leaves a half-written target that looks up to date",
                "add .DELETE_ON_ERROR: near the top",
            )
        )
    if oneshell and not re.search(r"-\w*e", shellflags):
        findings.append(
            finding(
                "MK014",
                "medium",
                1,
                ".ONESHELL without -e in .SHELLFLAGS: only the last line's failure stops make",
                ".SHELLFLAGS := -eu -o pipefail -c (with SHELL := bash) or -eu -c",
            )
        )

    reported_bash = False
    for body in recipes.values():
        for i, (n, cmd) in enumerate(body):
            code = re.sub(r"'[^']*'", "''", cmd)
            plain = code.lstrip("@-+ \t")
            if (
                not oneshell
                and re.match(r"^cd\s+[^;&|]+$", plain.strip())
                and not plain.rstrip().endswith("\\")
                and i + 1 < len(body)
            ):
                prev = body[i - 1][1] if i else ""
                if not prev.rstrip().endswith("\\"):
                    findings.append(
                        finding(
                            "MK003",
                            "medium",
                            n,
                            "cd on its own recipe line has no effect: every line runs in a new shell",
                            "join with the command: cd dir && cmd (or use $(MAKE) -C dir)",
                            cmd,
                        )
                    )
            if re.search(r"(?:^|[\s;&|])make(?:\s|$)", plain) and "$(MAKE)" not in cmd:
                findings.append(
                    finding(
                        "MK004",
                        "low",
                        n,
                        "calls make directly: -j, -n and flags are not passed down",
                        "use $(MAKE)",
                        cmd,
                    )
                )
            rm = re.search(r"(?:^|[\s;&|])rm\s+(-\w+\s+)*-\w*[rR]\w*\s+(?:--\s+)?(\S+)", plain)
            if rm and re.match(r"^\"?\$[({]", rm.group(2)) and not re.search(r"\$\(if |\$\(or |:\?", cmd):
                findings.append(
                    finding(
                        "MK005",
                        "medium",
                        n,
                        f"rm -r on '{rm.group(2)}': an empty variable turns this into rm -rf / or rm -rf ./",
                        "guard it: $(if $(DIR),,$(error DIR is empty)) or use a literal prefix: rm -rf ./$(DIR)",
                        cmd,
                    )
                )
            for m in re.finditer(r"(?<![$])\$([A-Za-z_][A-Za-z0-9_]+)", cmd):
                findings.append(
                    finding(
                        "MK009",
                        "high",
                        n,
                        f"${m.group(1)} is read by make as $({m.group(1)[0]}) followed by '{m.group(1)[1:]}'",
                        f"write $${m.group(1)} for a shell variable, or $({m.group(1)}) for a make variable",
                        cmd,
                    )
                )
                break
            if CURL_SH.search(code):
                findings.append(
                    finding(
                        "MK010",
                        "high",
                        n,
                        "pipes a download into a shell",
                        "download, verify a pinned checksum, then run",
                        cmd,
                    )
                )
            if re.search(r"(?:^|[\s;&|])sudo\s", plain):
                findings.append(
                    finding(
                        "MK011",
                        "low",
                        n,
                        "sudo inside a recipe prompts mid-build and runs as root",
                        "document 'sudo make install' instead, or install to a user prefix",
                        cmd,
                    )
                )
            if not shell_bash and not reported_bash and BASH_SYNTAX.search(code):
                findings.append(
                    finding(
                        "MK006",
                        "medium",
                        n,
                        "bash syntax in a recipe, but make runs recipes with /bin/sh (dash on Debian/Ubuntu)",
                        "add SHELL := bash and .SHELLFLAGS := -eu -o pipefail -c, or use POSIX syntax",
                        cmd,
                    )
                )
                reported_bash = True
    findings.sort(key=lambda f: (f["line"], -RANK[f["severity"]]))
    return findings


# --------------------------------------------------------------------------- justfile
def lint_just(text: str) -> list[dict]:
    findings: list[dict] = []
    lines = text.splitlines()
    settings: dict[str, str] = {}
    recipes: list[dict] = []
    current = None
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        if line[0] in " \t":
            if current is not None:
                current["body"].append((n, line))
            continue
        current = None
        s = line.strip()
        if s.startswith(("#", "[")) or s.startswith(("alias ", "import ", "mod ")):
            continue
        sm = re.match(r"^set\s+([\w-]+)\s*(?::=\s*(.*))?$", s)
        if sm:
            settings[sm.group(1)] = (sm.group(2) or "true").strip()
            continue
        if re.match(r"^(export\s+)?[A-Za-z_][\w-]*\s*:=", s):
            continue
        rm_ = JUST_RECIPE.match(line)
        if rm_:
            current = {"name": rm_.group(1), "line": n, "body": []}
            recipes.append(current)

    shell = settings.get("shell", "")
    bash_shell = "bash" in shell or "zsh" in shell
    if "dotenv-load" in settings and settings["dotenv-load"] != "false":
        findings.append(
            finding(
                "JF004",
                "info",
                1,
                "set dotenv-load exports every variable in .env to every recipe",
                "make sure .env is in .gitignore and contains no production secrets",
            )
        )
    if recipes and recipes[0]["name"] != "default" and not any(r["name"] == "default" for r in recipes):
        first = recipes[0]["name"]
        sev = "medium" if first in DESTRUCTIVE else "info"
        findings.append(
            finding(
                "JF006",
                sev,
                recipes[0]["line"],
                f"plain 'just' runs the first recipe, '{first}'",
                "add first: default:\\n    @just --list",
            )
        )
    for r in recipes:
        body = r["body"]
        if not body:
            continue
        indents = {re.match(r"^[ \t]+", ln).group(0)[0] for _, ln in body}
        if len(indents) > 1:
            findings.append(
                finding(
                    "JF008",
                    "high",
                    body[0][0],
                    f"recipe '{r['name']}' mixes tabs and spaces: just refuses to run it",
                    "indent every line of a recipe the same way",
                )
            )
        first_line = body[0][1].strip()
        shebang = first_line.startswith("#!")
        if shebang:
            if "bash" in first_line or first_line.endswith("sh"):
                text_body = "\n".join(ln for _, ln in body[1:])
                if not re.search(r"set\s+-\w*e", text_body) and " -e" not in first_line:
                    findings.append(
                        finding(
                            "JF002",
                            "medium",
                            body[0][0],
                            f"shebang recipe '{r['name']}' has no set -e: it keeps going after failures",
                            "add set -euo pipefail (bash) or set -eu (sh) as the second line",
                        )
                    )
        reported_bash = False
        for i, (n, ln) in enumerate(body):
            code = re.sub(r"'[^']*'", "''", ln.strip())
            plain = code.lstrip("@-")
            if not shebang and re.match(r"^cd\s+[^;&|]+$", plain) and i + 1 < len(body):
                findings.append(
                    finding(
                        "JF007",
                        "medium",
                        n,
                        "cd on its own line has no effect: each recipe line runs in a new shell",
                        "cd dir && cmd, a shebang recipe, or the [working-directory] attribute (recent just versions)",
                        ln,
                    )
                )
            rm = re.search(r"(?:^|[\s;&|])rm\s+(-\w+\s+)*-\w*[rR]\w*\s+(?:--\s+)?(\S+)", plain)
            if rm and re.match(r"^[\"']?(\{\{|\$)", rm.group(2)):
                findings.append(
                    finding(
                        "JF003",
                        "medium",
                        n,
                        f"rm -r on '{rm.group(2)}': an empty value deletes from / or the current directory",
                        "use a literal prefix (rm -rf ./{{dir}}) and check the parameter is not empty",
                        ln,
                    )
                )
            if CURL_SH.search(code):
                findings.append(
                    finding("JF005", "high", n, "pipes a download into a shell", "download, verify, then run", ln)
                )
            if not shebang and not bash_shell and not reported_bash and BASH_SYNTAX.search(code):
                findings.append(
                    finding(
                        "JF001",
                        "medium",
                        n,
                        "bash syntax in a recipe, but just runs lines with sh -cu by default",
                        'add set shell := ["bash", "-euo", "pipefail", "-c"] or use a shebang recipe',
                        ln,
                    )
                )
                reported_bash = True
    findings.sort(key=lambda f: (f["line"], -RANK[f["severity"]]))
    return findings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Lint Makefiles and justfiles (read-only).")
    p.add_argument("paths", nargs="+", help="Makefile, *.mk, justfile or a directory containing them")
    p.add_argument("--type", choices=["make", "just"], help="force the file type")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    p.add_argument("--ignore", default="", help="comma-separated ids to skip, e.g. MK008,JF006")
    args = p.parse_args(argv)
    ignore = {x.strip() for x in args.ignore.split(",") if x.strip()}
    files: list[Path] = []
    for raw in args.paths:
        path = Path(raw)
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                low = f.name.lower()
                if (
                    f.is_file()
                    and ".git" not in f.parts
                    and (low in ("makefile", "gnumakefile", "justfile", ".justfile") or low.endswith((".mk", ".just")))
                ):
                    files.append(f)
        else:
            files.append(path)
    results = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        kind = args.type or detect_type(str(f))
        found = lint_just(text) if kind == "just" else lint_make(text)
        results.append({"path": str(f), "type": kind, "findings": [x for x in found if x["id"] not in ignore]})
    if not results:
        print("error: no Makefile or justfile found", file=sys.stderr)
        return 2
    failing = sum(1 for r in results for f in r["findings"] if RANK[f["severity"]] >= RANK[args.fail_on])
    if args.json:
        print(json.dumps({"files": results, "failing": failing}, indent=2))
    else:
        for r in results:
            print(f"{r['path']} ({r['type']}): {len(r['findings'])} finding(s)")
            for f in r["findings"]:
                print(f"  {f['severity'].upper():6} {f['id']} line {f['line']}: {f['message']}")
                if f["snippet"]:
                    print(f"         > {f['snippet']}")
                print(f"         fix: {f['fix']}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
