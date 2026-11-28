#!/usr/bin/env python3
"""Generate a safe bash or POSIX sh script skeleton with argument parsing, logging, traps and cleanup.

The generated script has: strict mode, usage/--help, long and short options
(--name value, --name=value), required positional arguments, leveled logging to
stderr, --dry-run and --verbose, a temporary directory removed by an EXIT trap,
and optional flock locking. Prints to stdout unless --output is given; never
overwrites an existing file without --force.

Exit codes: 0 = ok, 2 = usage error or refusing to overwrite.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys

NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")


def parse_spec(spec: str) -> tuple[str, str]:
    """'name:help text' -> (name, help)."""
    name, _, help_text = spec.partition(":")
    name = name.strip()
    if not NAME_RE.match(name):
        raise ValueError(f"invalid name '{name}': use lowercase letters, digits and hyphens")
    return name, help_text.strip() or name.replace("-", " ")


def var(name: str) -> str:
    return name.upper().replace("-", "_")


def _usage(script: str, desc: str, flags, options, positionals, lock: bool) -> list[str]:
    pos = " ".join(var(p) for p, _ in positionals)
    lines = [
        "usage() {",
        "  cat <<EOF",
        f"Usage: $SCRIPT_NAME [options]{(' ' + pos) if pos else ''}",
        "",
        f"{desc}",
        "",
    ]
    if positionals:
        lines.append("Arguments:")
        for p, h in positionals:
            lines.append(f"  {var(p):<22} {h}")
        lines.append("")
    lines.append("Options:")
    for o, h in options:
        lines.append(f"  --{o} VALUE{' ' * max(1, 14 - len(o))}{h}")
    for f, h in flags:
        lines.append(f"  --{f}{' ' * max(1, 20 - len(f))}{h}")
    lines += [
        "  -n, --dry-run          print commands instead of running them",
        "  -v, --verbose          debug logging (same as LOG_LEVEL=debug)",
        "  -q, --quiet            only warnings and errors",
        "  -h, --help             show this help",
        "",
        "Environment:",
        "  LOG_LEVEL              debug, info (default), warn, error",
    ]
    if lock:
        lines.append(f"  LOCK_FILE              lock path (default: ${{TMPDIR:-/tmp}}/{script}.lock)")
    lines += ["EOF", "}"]
    return lines


def render_bash(script: str, desc: str, flags, options, positionals, lock: bool) -> str:
    out = [
        "#!/usr/bin/env bash",
        f"# {script}: {desc}",
        "#",
        "# Generated from the bash-script-template skill. Edit main() and keep the safety rails.",
        "set -Eeuo pipefail",
        "shopt -s inherit_errexit 2>/dev/null || true",
        "",
        'SCRIPT_NAME="$(basename -- "${BASH_SOURCE[0]}")"',
        "readonly SCRIPT_NAME",
        'SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"',
        "readonly SCRIPT_DIR",
        "",
        "# ----- defaults",
        "DRY_RUN=0",
        'LOG_LEVEL="${LOG_LEVEL:-info}"',
    ]
    for o, _ in options:
        out.append(f'{var(o)}=""')
    for f, _ in flags:
        out.append(f"{var(f)}=0")
    for p, _ in positionals:
        out.append(f'{var(p)}=""')
    out += [
        "",
        "# ----- logging (stderr, so stdout stays clean for data)",
        "_log() {",
        "  local level=$1; shift",
        "  local -i want=1 have=1",
        "  case $LOG_LEVEL in debug) want=0 ;; info) want=1 ;; warn) want=2 ;; error) want=3 ;; esac",
        "  case $level in DEBUG) have=0 ;; INFO) have=1 ;; WARN) have=2 ;; ERROR) have=3 ;; esac",
        "  if (( have >= want )); then",
        '    printf \'%s %-5s %s: %s\\n\' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$level" "$SCRIPT_NAME" "$*" >&2',
        "  fi",
        "}",
        'debug() { _log DEBUG "$@"; }',
        'info() { _log INFO "$@"; }',
        'warn() { _log WARN "$@"; }',
        'die() { _log ERROR "$@"; exit 1; }',
        'usage_error() { printf \'%s: %s\\n\' "$SCRIPT_NAME" "$*" >&2; printf \'Try %s --help\\n\' "$SCRIPT_NAME" >&2; exit 2; }',
        "",
        "# run CMD ARGS...: executes, or only prints with --dry-run. Pass arguments separately, never as one string.",
        "run() {",
        "  if (( DRY_RUN )); then",
        "    printf '[dry-run]' >&2; printf ' %q' \"$@\" >&2; printf '\\n' >&2",
        "  else",
        '    debug "+ $*"',
        '    "$@"',
        "  fi",
        "}",
        "",
        "# ----- cleanup and error reporting",
        'TMP_DIR=""',
        "cleanup() {",
        "  local status=$?",
        '  if [[ -n $TMP_DIR && -d $TMP_DIR ]]; then rm -rf -- "${TMP_DIR:?}"; fi',
        '  exit "$status"',
        "}",
        "on_error() {",
        '  _log ERROR "failed at line $1: $2 (exit $3)"',
        "}",
        "trap cleanup EXIT",
        'trap \'on_error "$LINENO" "$BASH_COMMAND" "$?"\' ERR',
        "trap 'exit 130' INT",
        "trap 'exit 143' TERM",
        "",
    ]
    out += _usage(script, desc, flags, options, positionals, lock)
    out += [
        "",
        "parse_args() {",
        "  local positional=()",
        "  while (( $# )); do",
        "    case $1 in",
        "      -h|--help) usage; exit 0 ;;",
        "      -n|--dry-run) DRY_RUN=1 ;;",
        "      -v|--verbose) LOG_LEVEL=debug ;;",
        "      -q|--quiet) LOG_LEVEL=warn ;;",
    ]
    for o, _ in options:
        v = var(o)
        out += [
            f'      --{o}) [[ $# -ge 2 ]] || usage_error "--{o} needs a value"; {v}=$2; shift ;;',
            f"      --{o}=*) {v}=${{1#*=}} ;;",
        ]
    for f, _ in flags:
        out.append(f"      --{f}) {var(f)}=1 ;;")
    out += [
        '      --) shift; positional+=("$@"); break ;;',
        '      -*) usage_error "unknown option: $1" ;;',
        '      *) positional+=("$1") ;;',
        "    esac",
        "    shift",
        "  done",
    ]
    n = len(positionals)
    if n:
        out += [
            f"  if (( ${{#positional[@]}} != {n} )); then",
            f'    usage_error "expected {n} argument(s), got ${{#positional[@]}}"',
            "  fi",
        ]
        for i, (p, _) in enumerate(positionals):
            out.append(f"  {var(p)}=${{positional[{i}]}}")
    else:
        out += [
            "  if (( ${#positional[@]} )); then",
            '    usage_error "unexpected argument: ${positional[0]}"',
            "  fi",
        ]
    out += ["}", ""]
    if lock:
        out += [
            "acquire_lock() {",
            '  local lock_file="${LOCK_FILE:-${TMPDIR:-/tmp}/$SCRIPT_NAME.lock}"',
            "  if command -v flock >/dev/null 2>&1; then",
            '    exec 9>"$lock_file"',
            '    flock -n 9 || die "another instance is running (lock: $lock_file)"',
            "  else",
            "    # macOS has no flock(1): fall back to an atomic mkdir lock",
            '    mkdir -- "$lock_file.d" 2>/dev/null || die "another instance is running (lock: $lock_file.d)"',
            '    LOCK_DIR="$lock_file.d"',
            "  fi",
            "}",
            "",
        ]
    out += [
        "main() {",
        '  parse_args "$@"',
    ]
    if lock:
        out += ["  acquire_lock"]
    out += [
        '  TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/$SCRIPT_NAME.XXXXXX")"',
        '  debug "script dir: $SCRIPT_DIR, temp dir: $TMP_DIR, dry-run: $DRY_RUN"',
    ]
    for p, _ in positionals:
        out.append(f'  info "{p}: ${var(p)}"')
    for o, _ in options + flags:
        out.append(f'  debug "{o}=${var(o)}"')
    out += [
        "",
        "  # TODO: replace with the real work. Use run for commands that change things:",
        '  run touch -- "$TMP_DIR/example"',
        "",
        '  info "done"',
        "}",
        "",
        'main "$@"',
        "",
    ]
    text = "\n".join(out)
    if lock:
        text = text.replace(
            '  if [[ -n $TMP_DIR && -d $TMP_DIR ]]; then rm -rf -- "${TMP_DIR:?}"; fi',
            '  if [[ -n $TMP_DIR && -d $TMP_DIR ]]; then rm -rf -- "${TMP_DIR:?}"; fi\n'
            '  if [[ -n ${LOCK_DIR:-} ]]; then rmdir -- "$LOCK_DIR" 2>/dev/null || true; fi',
        )
    return text


def render_sh(script: str, desc: str, flags, options, positionals, lock: bool) -> str:
    out = [
        "#!/bin/sh",
        f"# {script}: {desc}",
        "#",
        "# Generated from the bash-script-template skill (POSIX sh: dash, ash, BusyBox, bash --posix).",
        "set -eu",
        "",
        'SCRIPT_NAME=$(basename -- "$0")',
        "",
        "DRY_RUN=0",
        "LOG_LEVEL=${LOG_LEVEL:-info}",
    ]
    for o, _ in options:
        out.append(f'{var(o)}=""')
    for f, _ in flags:
        out.append(f"{var(f)}=0")
    for p, _ in positionals:
        out.append(f'{var(p)}=""')
    out += [
        "",
        "_log() {",
        "  level=$1",
        "  shift",
        "  case $LOG_LEVEL in debug) want=0 ;; warn) want=2 ;; error) want=3 ;; *) want=1 ;; esac",
        "  case $level in DEBUG) have=0 ;; WARN) have=2 ;; ERROR) have=3 ;; *) have=1 ;; esac",
        '  if [ "$have" -ge "$want" ]; then',
        '    printf \'%s %-5s %s: %s\\n\' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$level" "$SCRIPT_NAME" "$*" >&2',
        "  fi",
        "}",
        'debug() { _log DEBUG "$@"; }',
        'info() { _log INFO "$@"; }',
        'warn() { _log WARN "$@"; }',
        'die() { _log ERROR "$@"; exit 1; }',
        'usage_error() { printf \'%s: %s\\n\' "$SCRIPT_NAME" "$*" >&2; printf \'Try %s --help\\n\' "$SCRIPT_NAME" >&2; exit 2; }',
        "",
        "run() {",
        '  if [ "$DRY_RUN" -eq 1 ]; then',
        "    printf '[dry-run] %s\\n' \"$*\" >&2",
        "  else",
        '    debug "+ $*"',
        '    "$@"',
        "  fi",
        "}",
        "",
        'TMP_DIR=""',
        "cleanup() {",
        "  status=$?",
        '  if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then rm -rf -- "${TMP_DIR:?}"; fi',
    ]
    if lock:
        out.append('  if [ -n "${LOCK_DIR:-}" ]; then rmdir -- "$LOCK_DIR" 2>/dev/null || true; fi')
    out += [
        '  exit "$status"',
        "}",
        "trap cleanup EXIT",
        "trap 'exit 130' INT",
        "trap 'exit 143' TERM",
        "",
    ]
    out += _usage(script, desc, flags, options, positionals, lock)
    out += [
        "",
        "# Positional arguments are collected one per line; they must not contain newlines.",
        "parse_args() {",
        "  while [ $# -gt 0 ]; do",
        "    case $1 in",
        "      -h|--help) usage; exit 0 ;;",
        "      -n|--dry-run) DRY_RUN=1 ;;",
        "      -v|--verbose) LOG_LEVEL=debug ;;",
        "      -q|--quiet) LOG_LEVEL=warn ;;",
    ]
    for o, _ in options:
        v = var(o)
        out += [
            f'      --{o}) [ $# -ge 2 ] || usage_error "--{o} needs a value"; {v}=$2; shift ;;',
            f"      --{o}=*) {v}=${{1#*=}} ;;",
        ]
    for f, _ in flags:
        out.append(f"      --{f}) {var(f)}=1 ;;")
    out += [
        "      --) shift; break ;;",
        '      -*) usage_error "unknown option: $1" ;;',
        "      *) break ;;",
        "    esac",
        "    shift",
        "  done",
    ]
    n = len(positionals)
    out += [
        f"  if [ $# -ne {n} ]; then",
        f'    usage_error "expected {n} argument(s), got $#"',
        "  fi",
    ]
    for p, _ in positionals:
        out += [f"  {var(p)}=$1", "  shift"]
    out += ["}", ""]
    if lock:
        out += [
            "acquire_lock() {",
            "  lock_file=${LOCK_FILE:-${TMPDIR:-/tmp}/$SCRIPT_NAME.lock}",
            '  mkdir -- "$lock_file.d" 2>/dev/null || die "another instance is running (lock: $lock_file.d)"',
            '  LOCK_DIR="$lock_file.d"',
            "}",
            "",
        ]
    out += ["main() {", '  parse_args "$@"']
    if lock:
        out.append("  acquire_lock")
    out += [
        '  TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/$SCRIPT_NAME.XXXXXX")',
        '  debug "temp dir: $TMP_DIR, dry-run: $DRY_RUN"',
    ]
    for p, _ in positionals:
        out.append(f'  info "{p}: ${var(p)}"')
    for o, _ in options + flags:
        out.append(f'  debug "{o}=${var(o)}"')
    out += [
        "",
        "  # TODO: replace with the real work. Use run for commands that change things:",
        '  run touch -- "$TMP_DIR/example"',
        "",
        '  info "done"',
        "}",
        "",
        'main "$@"',
        "",
    ]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Generate a safe shell script skeleton (bash by default, --posix for /bin/sh).",
        epilog="Example: new_script.py --name sync-photos --desc 'Copy new photos' "
        "--arg 'src:source dir' --arg 'dest:target dir' --option 'exclude:glob to skip' --flag 'delete:remove extras' "
        "--lock --output sync-photos.sh",
    )
    p.add_argument("--name", required=True, help="script name (lowercase-with-hyphens)")
    p.add_argument("--desc", default="Describe what this script does.", help="one-line description for usage")
    p.add_argument("--arg", action="append", default=[], metavar="NAME[:HELP]", help="required positional argument")
    p.add_argument("--option", action="append", default=[], metavar="NAME[:HELP]", help="--NAME VALUE option")
    p.add_argument("--flag", action="append", default=[], metavar="NAME[:HELP]", help="boolean --NAME flag")
    p.add_argument("--posix", action="store_true", help="generate POSIX sh instead of bash")
    p.add_argument("--lock", action="store_true", help="add single-instance locking (flock, mkdir fallback)")
    p.add_argument("--output", "-o", help="write to this file (chmod +x) instead of stdout")
    p.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    p.add_argument("--json", action="store_true", help="print a JSON summary instead of the script (with --output)")
    args = p.parse_args(argv)
    try:
        if not NAME_RE.match(args.name):
            raise ValueError(f"invalid --name '{args.name}': use lowercase letters, digits and hyphens")
        if any(c in args.desc for c in "`$\\"):
            raise ValueError("--desc must not contain $, ` or backslashes")
        flags = [parse_spec(s) for s in args.flag]
        options = [parse_spec(s) for s in args.option]
        positionals = [parse_spec(s) for s in args.arg]
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    reserved = {"help", "dry-run", "verbose", "quiet"}
    names = [n for n, _ in flags + options + positionals]
    clash = sorted(reserved.intersection(n for n, _ in flags + options))
    if clash or len(names) != len(set(names)) or any(var(n) in ("DRY_RUN", "LOG_LEVEL", "TMP_DIR") for n in names):
        print(f"error: duplicate or reserved names: {clash or names}", file=sys.stderr)
        return 2
    render = render_sh if args.posix else render_bash
    text = render(args.name, args.desc, flags, options, positionals, args.lock)
    if not args.output:
        sys.stdout.write(text)
        return 0
    if os.path.exists(args.output) and not args.force:
        print(f"error: {args.output} exists; use --force to overwrite", file=sys.stderr)
        return 2
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(text)
    mode = os.stat(args.output).st_mode
    os.chmod(args.output, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    summary = {
        "output": args.output,
        "shell": "sh" if args.posix else "bash",
        "arguments": [n for n, _ in positionals],
        "options": [n for n, _ in options],
        "flags": [n for n, _ in flags],
        "lock": args.lock,
        "lines": text.count("\n"),
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"wrote {args.output} ({summary['shell']}, {summary['lines']} lines); try: {args.output} --help")
    return 0


if __name__ == "__main__":
    sys.exit(main())
