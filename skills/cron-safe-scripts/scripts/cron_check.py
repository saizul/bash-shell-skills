#!/usr/bin/env python3
"""Audit a crontab: schedule syntax, next run times, unescaped %, locking, PATH, output handling.

Reads a crontab file (crontab -l > my.cron) or a system crontab (/etc/crontab,
/etc/cron.d/*, which have a user field: --system, auto-detected for /etc/cron*).
Read-only, offline, Python standard library only.

Exit codes: 0 = no findings at or above --fail-on, 1 = findings, 2 = error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys

SEVERITIES = ["info", "low", "medium", "high"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
FIELDS = [
    ("minute", 0, 59, None),
    ("hour", 0, 23, None),
    ("day of month", 1, 31, None),
    ("month", 1, 12, MONTHS),
    ("day of week", 0, 7, DAYS),
]
SPECIALS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
ENV_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
LOCK_RE = re.compile(r"\b(flock|lockf|lckdo|run-one|solo|chronic|cron-wrapper(?:\.sh)?|setlock)\b")
BUILTINS = {
    "cd", "test", "[", "echo", "printf", "true", "false", "exec", "export", ".", "set", "exit", "if", "for",
    "while", "nice", "ionice", "env", "sleep", "timeout", "sh", "bash", "flock", "umask", "{", "(",
}  # fmt: skip
BASHISM_RE = re.compile(r"\[\[|(?:^|[\s;&|])source\s|&>|<\(|\$'|(?<![$\w])\{\w+,\w+\}")


class ScheduleError(ValueError):
    pass


def parse_field(text: str, index: int) -> tuple[set[int], bool]:
    """Return (allowed values, restricted?) for one cron field."""
    name, lo, hi, names = FIELDS[index]
    values: set[int] = set()
    for part in text.split(","):
        if not part:
            raise ScheduleError(f"{name}: empty list item in '{text}'")
        step = 1
        if "/" in part:
            part, _, step_s = part.partition("/")
            if not step_s.isdigit() or int(step_s) == 0:
                raise ScheduleError(f"{name}: invalid step '/{step_s}'")
            step = int(step_s)
        if part == "*":
            start, end = lo, hi
        else:
            bounds = part.split("-")
            if len(bounds) > 2:
                raise ScheduleError(f"{name}: invalid range '{part}'")
            nums = [_value(b, name, lo, hi, names) for b in bounds]
            start = nums[0]
            end = nums[-1] if len(nums) == 2 else (hi if step > 1 else nums[0])
            if end < start:
                raise ScheduleError(f"{name}: range '{part}' runs backwards")
        values.update(range(start, end + 1, step))
    if index == 4 and 7 in values:
        values.discard(7)
        values.add(0)
    return values, not text.startswith("*")


def _value(token: str, name: str, lo: int, hi: int, names) -> int:
    if names and token.lower() in names:
        return names.index(token.lower()) + (1 if name == "month" else 0)
    if not token.isdigit():
        raise ScheduleError(f"{name}: '{token}' is not a number" + (" or name" if names else ""))
    v = int(token)
    if not lo <= v <= hi:
        raise ScheduleError(f"{name}: {v} is outside {lo}-{hi}")
    return v


def parse_schedule(fields: list[str]) -> list[tuple[set[int], bool]]:
    if len(fields) != 5:
        raise ScheduleError("expected 5 schedule fields")
    return [parse_field(f, i) for i, f in enumerate(fields)]


def day_matches(sched, day: dt.date) -> bool:
    (_, _), (_, _), (dom, dom_r), (months, _), (dow, dow_r) = sched
    if day.month not in months:
        return False
    cron_dow = (day.weekday() + 1) % 7
    in_dom, in_dow = day.day in dom, cron_dow in dow
    if dom_r and dow_r:
        return in_dom or in_dow  # Vixie/cronie: either field may match
    return in_dom and in_dow


def next_runs(sched, start: dt.datetime, count: int, years: int = 5) -> list[dt.datetime]:
    """Next `count` run times strictly after `start` (naive local time), searching `years` ahead."""
    (minutes, _), (hours, _) = sched[0], sched[1]
    runs: list[dt.datetime] = []
    day = start.date()
    last = day + dt.timedelta(days=366 * years)
    while day <= last and len(runs) < count:
        if day_matches(sched, day):
            for h in sorted(hours):
                for m in sorted(minutes):
                    t = dt.datetime(day.year, day.month, day.day, h, m)
                    if t > start:
                        runs.append(t)
                        if len(runs) == count:
                            return runs
        day += dt.timedelta(days=1)
    return runs


def describe(fields: list[str]) -> str:
    m, h, dom, mon, dow = fields
    parts = []
    if m == "*" and h == "*":
        parts.append("every minute")
    elif m.startswith("*/") and h == "*":
        parts.append(f"every {m[2:]} minutes")
    elif m.isdigit() and h == "*":
        parts.append(f"at minute {m} of every hour")
    elif m.isdigit() and h.isdigit():
        parts.append(f"at {int(h):02d}:{int(m):02d}")
    elif m.isdigit() and h.startswith("*/"):
        parts.append(f"at minute {m} every {h[2:]} hours")
    else:
        parts.append(f"minute {m}, hour {h}")
    if dom != "*":
        parts.append(f"on day-of-month {dom}")
    if mon != "*":
        parts.append(f"in month {mon}")
    if dow != "*":
        names = {"1-5": "Monday to Friday", "0,6": "weekends", "6,0": "weekends", "0": "Sunday", "7": "Sunday"}
        label = names.get(dow) or (DAYS[int(dow)].title() if dow.isdigit() and int(dow) < 7 else dow)
        parts.append(("or " if dom != "*" else "on ") + f"day-of-week {label}")
    return " ".join(parts)


def interval_minutes(sched, fields: list[str]) -> int | None:
    """Rough shortest gap between runs in minutes (None if more than a day)."""
    minutes, hours = sorted(sched[0][0]), sorted(sched[1][0])
    if len(hours) == 24 or fields[1].startswith("*"):
        if len(minutes) == 1:
            return 60 if len(hours) == 24 else None
        gaps = [b - a for a, b in zip(minutes, minutes[1:])] + [60 - minutes[-1] + minutes[0]]
        return min(gaps)
    return None


def unescaped_percent(cmd: str) -> bool:
    return bool(re.search(r"(?<!\\)%", cmd))


def finding(cid: str, sev: str, line: int, msg: str, fix: str) -> dict:
    return {"id": cid, "severity": sev, "line": line, "message": msg, "fix": fix}


def check_crontab(text: str, system: bool = False, now: dt.datetime | None = None, count: int = 3) -> dict:
    now = now or dt.datetime.now().replace(second=0, microsecond=0)
    env: dict[str, str] = {}
    jobs: list[dict] = []
    findings: list[dict] = []
    seen_cmds: dict[str, int] = {}
    if text and not text.endswith("\n"):
        findings.append(
            finding(
                "CR008",
                "medium",
                text.count("\n") + 1,
                "the file does not end with a newline: cron may ignore the last line",
                "add a trailing newline (crontab -e normally does)",
            )
        )
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        em = ENV_RE.match(line)
        if em:
            key, value = em.group(1), em.group(2).strip().strip("\"'")
            env[key] = value
            if "$" in value or value.startswith("~"):
                findings.append(
                    finding(
                        "CR014",
                        "medium",
                        lineno,
                        f"{key}={value}: cron does not expand variables or ~ in environment lines",
                        f"write the full value, e.g. {key}=/usr/local/bin:/usr/bin:/bin",
                    )
                )
            continue
        parts = line.split()
        user = None
        if parts[0].startswith("@"):
            special = parts[0].lower()
            if special == "@reboot":
                fields = None
            elif special in SPECIALS:
                fields = SPECIALS[special].split()
            else:
                findings.append(finding("CR001", "high", lineno, f"unknown schedule {parts[0]}", "use 5 fields"))
                continue
            rest = parts[1:]
        else:
            fields, rest = parts[:5], parts[5:]
        if system:
            if not rest:
                findings.append(
                    finding("CR001", "high", lineno, "missing user field", "system crontabs: m h dom mon dow user cmd")
                )
                continue
            user, rest = rest[0], rest[1:]
        # recover the command text with original spacing
        cmd = raw.split(None, (1 if parts[0].startswith("@") else 5) + (1 if system else 0))[-1].strip() if rest else ""
        if not cmd:
            findings.append(finding("CR001", "high", lineno, "no command after the schedule", "add the command"))
            continue
        job = {"line": lineno, "schedule": " ".join(fields) if fields else "@reboot", "user": user, "command": cmd}
        sched = None
        if fields:
            try:
                sched = parse_schedule(fields)
            except ScheduleError as exc:
                findings.append(finding("CR001", "high", lineno, f"invalid schedule: {exc}", "see `man 5 crontab`"))
                jobs.append(job)
                continue
            job["description"] = describe(fields)
            runs = next_runs(sched, now, count)
            job["next_runs"] = [r.strftime("%Y-%m-%d %H:%M") for r in runs]
            if not runs:
                findings.append(
                    finding(
                        "CR012",
                        "high",
                        lineno,
                        f"'{job['schedule']}' never runs (no matching date in the next 5 years)",
                        "check day-of-month against the month (e.g. 30 2 never exists)",
                    )
                )
            if sched[2][1] and sched[4][1]:
                findings.append(
                    finding(
                        "CR013",
                        "info",
                        lineno,
                        "both day-of-month and day-of-week are set: cron runs when EITHER matches",
                        "to run on e.g. the first Monday, use '* * 1-7 * *' with a date +%u test in the command "
                        "(escape % as \\%)",
                    )
                )
        else:
            job["description"] = "once when the cron daemon starts"
            findings.append(
                finding(
                    "CR010",
                    "info",
                    lineno,
                    "@reboot runs when cron starts, possibly before network and mounts are ready",
                    "add a wait for the dependency, or use a systemd service with After=network-online.target",
                )
            )
        jobs.append(job)

        if unescaped_percent(cmd):
            findings.append(
                finding(
                    "CR002",
                    "high",
                    lineno,
                    "unescaped % in the command: cron turns it into a newline and passes the rest as stdin",
                    "escape it as \\% (date +\\%F) or move the command into a script",
                )
            )
        redirects_out = bool(re.search(r"(?:^|[^0-9&])>{1,2}|&>", cmd))
        discards_all = bool(re.search(r">\s*/dev/null\s+2>&1|&>\s*/dev/null|2>\s*/dev/null", cmd))
        logs = bool(re.search(r"\blogger\b|>>?\s*\S*log", cmd))
        if discards_all and not logs:
            findings.append(
                finding(
                    "CR003",
                    "medium",
                    lineno,
                    "all output including errors goes to /dev/null: failures are invisible",
                    "log instead: >>/var/log/job.log 2>&1, or 2>&1 | logger -t job, or the cron-wrapper.sh asset",
                )
            )
        elif not redirects_out and "logger" not in cmd and not LOCK_RE.search(cmd):
            mailto = env.get("MAILTO")
            if mailto:
                where = f"output is mailed to MAILTO={mailto}"
            elif mailto == "":
                where = "MAILTO is empty, so output and errors are silently discarded"
            else:
                where = "output is mailed to the crontab owner (often lost)"
            findings.append(
                finding(
                    "CR003",
                    "info" if mailto else "low",
                    lineno,
                    where,
                    "redirect to a log file (>>file 2>&1) or set MAILTO to a monitored address",
                )
            )
        if sched is not None:
            gap = interval_minutes(sched, fields)
            if gap is not None and gap <= 15 and not LOCK_RE.search(cmd):
                findings.append(
                    finding(
                        "CR004",
                        "medium",
                        lineno,
                        f"runs every {gap} min without a lock: a slow run overlaps the next one",
                        "wrap it: flock -n /tmp/job.lock cmd (Linux) or use the cron-wrapper.sh asset",
                    )
                )
        first = _first_command(cmd)
        if first:
            if first.startswith("./") or ("/" in first and not first.startswith(("/", "~", "$"))):
                findings.append(
                    finding(
                        "CR005",
                        "medium",
                        lineno,
                        f"'{first}' is relative: cron starts in the home directory, not your project",
                        "use an absolute path (/home/app/bin/job.sh) or cd /abs/dir && ./job.sh",
                    )
                )
            elif "PATH" not in env and "/" not in first and not first.startswith("$") and first not in BUILTINS:
                findings.append(
                    finding(
                        "CR005",
                        "low",
                        lineno,
                        f"'{first}' is found via PATH, and cron's PATH is only /usr/bin:/bin",
                        "use the absolute path (command -v " + first + ") or set PATH=... at the top of the crontab",
                    )
                )
        shell = env.get("SHELL", "/bin/sh")
        if "bash" not in shell and BASHISM_RE.search(cmd):
            findings.append(
                finding(
                    "CR006",
                    "medium",
                    lineno,
                    "bash syntax in a cron command, but cron runs commands with /bin/sh",
                    "set SHELL=/bin/bash in the crontab, or move the command into a bash script",
                )
            )
        if re.search(r"(?:^|[\s;&|])sudo\s", cmd):
            findings.append(
                finding(
                    "CR007",
                    "medium",
                    lineno,
                    "sudo in cron has no terminal for a password and hides which user really runs the job",
                    "put the job in root's crontab (sudo crontab -e) or /etc/cron.d with a user field",
                )
            )
        if re.search(r"(?:^|[\s;&|(])cd\s+\S+\s*;", cmd):
            findings.append(
                finding(
                    "CR009",
                    "medium",
                    lineno,
                    "'cd dir; cmd' runs cmd in the home directory when cd fails",
                    "use cd /abs/dir && cmd",
                )
            )
        key = f"{job['schedule']} {cmd}"
        if key in seen_cmds:
            findings.append(
                finding("CR011", "low", lineno, f"duplicate of line {seen_cmds[key]}", "remove one of them")
            )
        else:
            seen_cmds[key] = lineno
    findings.sort(key=lambda f: (f["line"], -RANK[f["severity"]]))
    return {"env": env, "jobs": jobs, "findings": findings}


def _first_command(cmd: str) -> str:
    words = cmd.split()
    for w in words:
        if ENV_RE.match(w) and "=" in w:
            continue
        return w.strip("(")
    return ""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Audit a crontab file: schedules, next runs and common cron pitfalls.")
    p.add_argument("path", help="crontab file, or - for stdin (e.g. crontab -l | cron_check.py -)")
    p.add_argument("--system", action="store_true", help="system crontab format with a user field")
    p.add_argument("--next", type=int, default=3, metavar="N", help="show the next N run times (default 3)")
    p.add_argument("--from", dest="start", help="compute next runs after this time, 'YYYY-MM-DD HH:MM'")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=SEVERITIES, default="medium", help="exit 1 at this severity (default medium)")
    args = p.parse_args(argv)
    try:
        start = dt.datetime.strptime(args.start, "%Y-%m-%d %H:%M") if args.start else None
    except ValueError:
        print("error: --from must look like '2026-01-31 23:59'", file=sys.stderr)
        return 2
    try:
        if args.path == "-":
            text = sys.stdin.read()
        else:
            with open(args.path, encoding="utf-8") as fh:
                text = fh.read()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    system = args.system or args.path.startswith("/etc/cron")
    result = check_crontab(text, system=system, now=start, count=max(0, args.next))
    failing = sum(1 for f in result["findings"] if RANK[f["severity"]] >= RANK[args.fail_on])
    result["failing"] = failing
    if args.json:
        print(json.dumps(result, indent=2))
        return 1 if failing else 0
    by_line: dict[int, list[dict]] = {}
    for f in result["findings"]:
        by_line.setdefault(f["line"], []).append(f)
    if result["env"]:
        print("environment: " + ", ".join(f"{k}={v}" for k, v in result["env"].items()))
    for job in result["jobs"]:
        print(f"line {job['line']}: {job['schedule']}  {job['command']}")
        if job.get("description"):
            print(f"  when: {job['description']}")
        if job.get("next_runs"):
            print("  next: " + ", ".join(job["next_runs"]))
        for f in by_line.pop(job["line"], []):
            print(f"  {f['severity'].upper():6} {f['id']}: {f['message']}\n         fix: {f['fix']}")
    for line, items in sorted(by_line.items()):
        for f in items:
            print(f"line {line}: {f['severity'].upper()} {f['id']}: {f['message']}\n         fix: {f['fix']}")
    print(f"\n{len(result['jobs'])} job(s), {len(result['findings'])} finding(s), {failing} at or above {args.fail_on}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
