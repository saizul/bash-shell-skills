#!/usr/bin/env python3
"""Dry-run-first bulk file operations: regex rename, prune old files to quarantine, timestamped backup, undo.

Every command only prints a plan unless --apply is given. Nothing is ever
overwritten. prune moves files to a quarantine folder instead of deleting them
(permanent deletion needs both --apply and --delete). rename and prune write an
undo log that `undo` replays. System and home directories are refused as roots.
Python standard library only, no network.

Exit codes: 0 = ok, 1 = conflicts (nothing changed), 2 = usage error or refused path.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import sys
from pathlib import Path

STATE_DIR = ".safe-ops"
PROTECTED = {
    "/", "/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/opt", "/proc", "/root", "/run", "/sbin", "/srv",
    "/sys", "/tmp", "/usr", "/var", "/home", "/Users", "/System", "/Library", "/Applications", "/private",
    "/private/tmp", "/private/var", "/private/etc", "/Volumes",
}  # fmt: skip


class Refused(Exception):
    pass


def stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def check_root(root: Path) -> Path:
    if not root.exists():
        raise Refused(f"{root} does not exist")
    real = root.resolve()
    home = Path(os.path.expanduser("~")).resolve()
    if str(real) in PROTECTED or real == home or real == Path(real.anchor):
        raise Refused(f"refusing to work on {real}: pick a specific project or data directory")
    return real


def iter_files(root: Path, recursive: bool, include_dirs: bool = False):
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in (STATE_DIR, ".git"))
            base = Path(dirpath)
            names = filenames + (dirnames if include_dirs else [])
            for name in sorted(names):
                yield base / name
    else:
        for p in sorted(root.iterdir()):
            if p.name in (STATE_DIR, ".git"):
                continue
            if p.is_file() or p.is_symlink() or (include_dirs and p.is_dir()):
                yield p


def write_log(root: Path, kind: str, moves: list[dict]) -> Path:
    log_dir = root / STATE_DIR
    log_dir.mkdir(exist_ok=True)
    log = log_dir / f"undo-{kind}-{stamp()}.json"
    n = 1
    while log.exists():
        log = log_dir / f"undo-{kind}-{stamp()}-{n}.json"
        n += 1
    log.write_text(json.dumps({"kind": kind, "root": str(root), "moves": moves}, indent=2), encoding="utf-8")
    return log


def same_file(a: Path, b: Path) -> bool:
    """True when a and b are the same directory entry (case-only rename on macOS/Windows)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# --------------------------------------------------------------------------- rename
def plan_rename(root: Path, pattern: str, replacement: str, recursive: bool, include_dirs: bool) -> dict:
    rx = re.compile(pattern)
    moves, conflicts = [], []
    targets: dict[str, str] = {}
    for p in iter_files(root, recursive, include_dirs):
        new_name = rx.sub(replacement, p.name)
        if new_name == p.name:
            continue
        if not new_name or "/" in new_name or new_name in (".", ".."):
            conflicts.append({"from": str(p), "to": new_name, "reason": "invalid new name"})
            continue
        dest = p.with_name(new_name)
        if str(dest) in targets:
            conflicts.append({"from": str(p), "to": str(dest), "reason": f"same target as {targets[str(dest)]}"})
            continue
        if (dest.exists() or dest.is_symlink()) and not same_file(dest, p):
            conflicts.append({"from": str(p), "to": str(dest), "reason": "target exists"})
            continue
        targets[str(dest)] = str(p)
        moves.append({"from": str(p), "to": str(dest)})
    # deepest paths first so renaming a directory does not invalidate its children
    moves.sort(key=lambda m: m["from"].count(os.sep), reverse=True)
    return {"moves": moves, "conflicts": conflicts}


def apply_moves(moves: list[dict]) -> list[dict]:
    done = []
    for m in moves:
        src, dst = Path(m["from"]), Path(m["to"])
        if (dst.exists() or dst.is_symlink()) and not same_file(dst, src):
            raise Refused(f"{dst} appeared while applying; stopped after {len(done)} change(s)")
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
        done.append(m)
    return done


# --------------------------------------------------------------------------- prune
def plan_prune(root: Path, days: float, globs: list[str], recursive: bool, now: float | None = None) -> dict:
    cutoff = (now if now is not None else dt.datetime.now().timestamp()) - days * 86400
    items = []
    total = 0
    for p in iter_files(root, recursive):
        if p.is_symlink() or not p.is_file():
            continue
        if globs and not any(fnmatch.fnmatch(p.name, g) for g in globs):
            continue
        st = p.stat()
        if st.st_mtime < cutoff:
            items.append(
                {
                    "path": str(p),
                    "size": st.st_size,
                    "modified": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                }
            )
            total += st.st_size
    return {"files": items, "bytes": total}


# --------------------------------------------------------------------------- backup
def backup(path: Path, dest: Path | None, apply: bool) -> dict:
    if not path.exists():
        raise Refused(f"{path} does not exist")
    target_dir = dest or path.parent
    target = target_dir / f"{path.name}.bak-{stamp()}"
    n = 1
    while target.exists():
        target = target_dir / f"{path.name}.bak-{stamp()}-{n}"
        n += 1
    if apply:
        target_dir.mkdir(parents=True, exist_ok=True)
        if path.is_dir() and not path.is_symlink():
            shutil.copytree(path, target, symlinks=True)
        else:
            shutil.copy2(path, target, follow_symlinks=False)
    return {"source": str(path), "backup": str(target), "applied": apply}


# --------------------------------------------------------------------------- CLI
def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Dry-run-first bulk file operations (rename, prune, backup, undo). Prints a plan unless --apply."
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rename", help="rename files whose name matches a regex")
    r.add_argument("root")
    r.add_argument("--match", required=True, help="Python regex applied to the file name")
    r.add_argument("--replace", required=True, help=r"replacement, \1 for groups")
    r.add_argument("--recursive", "-r", action="store_true")
    r.add_argument("--include-dirs", action="store_true", help="rename directories too")
    pr = sub.add_parser("prune", help="move files older than N days to a quarantine folder")
    pr.add_argument("root")
    pr.add_argument("--older-than", type=float, required=True, metavar="DAYS")
    pr.add_argument("--glob", action="append", default=[], help="only names matching this glob (repeatable)")
    pr.add_argument("--recursive", "-r", action="store_true")
    pr.add_argument("--quarantine", help=f"folder for moved files (default ROOT/{STATE_DIR}/quarantine-TIMESTAMP)")
    pr.add_argument("--delete", action="store_true", help="delete permanently instead (needs --apply)")
    b = sub.add_parser("backup", help="copy a file or folder to NAME.bak-TIMESTAMP")
    b.add_argument("path")
    b.add_argument("--dest", help="folder for the copy (default: next to the source)")
    u = sub.add_parser("undo", help="reverse a rename or prune using its undo log")
    u.add_argument("log")
    for sp in (r, pr, b, u):
        sp.add_argument("--apply", action="store_true", help="make the changes (default: dry run)")
        sp.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    mode = "APPLY" if args.apply else "DRY RUN"
    try:
        if args.cmd == "rename":
            root = check_root(Path(args.root))
            try:
                plan = plan_rename(root, args.match, args.replace, args.recursive, args.include_dirs)
            except re.error as exc:
                print(f"error: bad --match regex: {exc}", file=sys.stderr)
                return 2
            result = {"mode": mode, **plan, "applied": 0, "undo_log": None}
            if plan["conflicts"]:
                result["note"] = "conflicts found: nothing was changed"
            elif args.apply and plan["moves"]:
                done = apply_moves(plan["moves"])
                result["applied"] = len(done)
                result["undo_log"] = str(write_log(root, "rename", done))
            status = 1 if plan["conflicts"] else 0
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(
                    f"[{mode}] rename in {root}: {len(plan['moves'])} change(s), {len(plan['conflicts'])} conflict(s)"
                )
                for m in plan["moves"]:
                    print(f"  {os.path.relpath(m['from'], root)} -> {os.path.relpath(m['to'], root)}")
                for c in plan["conflicts"]:
                    print(f"  CONFLICT {os.path.relpath(c['from'], root)} -> {c['to']}: {c['reason']}")
                if result.get("note"):
                    print(result["note"])
                elif args.apply:
                    print(f"renamed {result['applied']}; undo with: safe_ops.py undo {result['undo_log']} --apply")
                elif plan["moves"]:
                    print("dry run: re-run with --apply to rename")
            return status

        if args.cmd == "prune":
            root = check_root(Path(args.root))
            if args.delete and not args.apply:
                print("note: --delete only takes effect together with --apply", file=sys.stderr)
            plan = plan_prune(root, args.older_than, args.glob, args.recursive)
            quarantine = Path(args.quarantine) if args.quarantine else root / STATE_DIR / f"quarantine-{stamp()}"
            result = {"mode": mode, **plan, "action": "delete" if args.delete else "quarantine", "undo_log": None}
            if args.apply and plan["files"]:
                if args.delete:
                    for item in plan["files"]:
                        os.remove(item["path"])
                else:
                    moves = [
                        {"from": it["path"], "to": str(quarantine / os.path.relpath(it["path"], root))}
                        for it in plan["files"]
                    ]
                    apply_moves(moves)
                    result["quarantine"] = str(quarantine)
                    result["undo_log"] = str(write_log(root, "prune", moves))
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                verb = "delete" if args.delete else f"move to {quarantine}"
                print(
                    f"[{mode}] prune {root}: {len(plan['files'])} file(s), {human(plan['bytes'])} {'' if args.apply else 'would '}{verb}"
                )
                for it in plan["files"][:50]:
                    print(f"  {it['modified']}  {human(it['size']):>9}  {os.path.relpath(it['path'], root)}")
                if len(plan["files"]) > 50:
                    print(f"  ... and {len(plan['files']) - 50} more (use --json for all)")
                if args.apply and plan["files"]:
                    if args.delete:
                        print("deleted permanently")
                    else:
                        print(f"moved; undo with: safe_ops.py undo {result['undo_log']} --apply")
                elif plan["files"]:
                    print("dry run: re-run with --apply to " + ("delete" if args.delete else "quarantine"))
            return 0

        if args.cmd == "backup":
            result = backup(Path(args.path), Path(args.dest) if args.dest else None, args.apply)
            if args.json:
                print(json.dumps({"mode": mode, **result}, indent=2))
            else:
                print(f"[{mode}] {result['source']} -> {result['backup']}")
            return 0

        if args.cmd == "undo":
            data = json.loads(Path(args.log).read_text(encoding="utf-8"))
            moves = [{"from": m["to"], "to": m["from"]} for m in reversed(data.get("moves", []))]
            missing = [m for m in moves if not Path(m["from"]).exists()]
            blocked = [m for m in moves if Path(m["to"]).exists()]
            result = {"mode": mode, "moves": moves, "missing": missing, "blocked": blocked, "applied": 0}
            ok = not missing and not blocked
            if args.apply and ok:
                result["applied"] = len(apply_moves(moves))
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"[{mode}] undo {data.get('kind')}: {len(moves)} move(s)")
                for m in moves:
                    print(f"  {m['from']} -> {m['to']}")
                for m in missing:
                    print(f"  MISSING {m['from']}")
                for m in blocked:
                    print(f"  BLOCKED {m['to']} already exists")
                if not ok:
                    print("nothing was changed")
            return 0 if ok else 1
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
