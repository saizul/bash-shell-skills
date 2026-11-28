import datetime as dt
import json
import subprocess
import time

import pytest

from conftest import FIXTURES, SKILLS, load_script, run_script

SKILL = "cron-safe-scripts"
SCRIPT = "cron_check.py"
cron = load_script(SKILL, SCRIPT)
CRON = FIXTURES / "cron"
WRAPPER = SKILLS / SKILL / "assets" / "cron-wrapper.sh"
NOW = dt.datetime(2026, 2, 27, 10, 0)


def check(text: str, **kw) -> dict:
    return cron.check_crontab(text, now=NOW, **kw)


def ids(text: str, **kw) -> list[str]:
    return [f["id"] for f in check(text, **kw)["findings"]]


def test_bad_fixture():
    res = check((CRON / "bad.cron").read_text())
    found = {(f["line"], f["id"]) for f in res["findings"]}
    for item in [
        (3, "CR014"), (4, "CR004"), (5, "CR003"), (5, "CR004"), (5, "CR009"), (6, "CR002"), (7, "CR012"),
        (8, "CR013"), (9, "CR005"), (10, "CR007"), (11, "CR006"), (11, "CR010"), (12, "CR001"), (14, "CR011"),
    ]:  # fmt: skip
        assert item in found, item
    msgs = [f["message"] for f in res["findings"] if f["id"] == "CR003" and f["line"] == 4]
    assert msgs and "MAILTO is empty" in msgs[0]


@pytest.mark.parametrize("name,system", [("good.cron", False), ("system.cron", True)])
def test_good_fixtures(name, system):
    res = check((CRON / name).read_text(), system=system)
    assert res["findings"] == []
    assert all(job["next_runs"] for job in res["jobs"])


def test_system_crontab_user_field():
    res = check((CRON / "system.cron").read_text(), system=True)
    assert [j["user"] for j in res["jobs"]] == ["www-data", "root"]
    assert res["jobs"][1]["command"].startswith("/usr/sbin/certbot")
    assert "CR001" in ids("0 4 * * *\n", system=True)


def test_missing_final_newline():
    assert "CR008" in ids((CRON / "nonewline.cron").read_text())
    assert "CR008" not in ids("0 5 * * * /bin/true >> /var/log/x.log 2>&1\n")


@pytest.mark.parametrize(
    "fields,expected",
    [
        ("*/15 * * * *", ["2026-02-27 10:15", "2026-02-27 10:30", "2026-02-27 10:45"]),
        ("0 9 * * 1-5", ["2026-03-02 09:00", "2026-03-03 09:00", "2026-03-04 09:00"]),  # 27 Feb 2026 is a Friday
        ("30 2 29 2 *", ["2028-02-29 02:30"]),
        ("0 0 1 jan,jul *", ["2026-07-01 00:00", "2027-01-01 00:00", "2027-07-01 00:00"]),
        ("0 12 * * 7", ["2026-03-01 12:00", "2026-03-08 12:00", "2026-03-15 12:00"]),
        ("15 4 1 * 1", ["2026-03-01 04:15", "2026-03-02 04:15", "2026-03-09 04:15"]),  # OR semantics
        ("0 0-23/6 * * *", ["2026-02-27 12:00", "2026-02-27 18:00", "2026-02-28 00:00"]),
        ("5-10/5 10 27 2 *", ["2026-02-27 10:05", "2026-02-27 10:10", "2027-02-27 10:05"]),
    ],
)
def test_next_runs(fields, expected):
    sched = cron.parse_schedule(fields.split())
    runs = [r.strftime("%Y-%m-%d %H:%M") for r in cron.next_runs(sched, NOW, len(expected))]
    assert runs == expected


@pytest.mark.parametrize(
    "fields,message",
    [
        ("60 * * * *", "outside 0-59"),
        ("* 24 * * *", "outside 0-23"),
        ("* * 0 * *", "outside 1-31"),
        ("* * * 13 *", "outside 1-12"),
        ("* * * * 8", "outside 0-7"),
        ("*/0 * * * *", "invalid step"),
        ("5-1 * * * *", "backwards"),
        ("a * * * *", "not a number"),
        ("1,,2 * * * *", "empty list item"),
        ("* * * foo *", "not a number or name"),
    ],
)
def test_invalid_fields(fields, message):
    with pytest.raises(cron.ScheduleError, match=message):
        cron.parse_schedule(fields.split())


def test_specials_and_descriptions():
    res = check("@daily /usr/bin/true >> /var/log/t.log 2>&1\n@hourly /usr/bin/true >> /var/log/t.log 2>&1\n@bogus x\n")
    assert [j["schedule"] for j in res["jobs"]] == ["0 0 * * *", "0 * * * *"]
    assert "CR001" in [f["id"] for f in res["findings"]]
    assert cron.describe(["*/5", "*", "*", "*", "*"]) == "every 5 minutes"
    assert cron.describe(["30", "2", "*", "*", "1-5"]) == "at 02:30 on day-of-week Monday to Friday"
    assert cron.describe(["0", "*", "*", "*", "*"]) == "at minute 0 of every hour"


@pytest.mark.parametrize(
    "line,cid,present",
    [
        ("* * * * * /x.sh >> /var/log/x.log 2>&1", "CR004", True),
        ("*/15 * * * * /x.sh >> /var/log/x.log 2>&1", "CR004", True),
        ("*/20 * * * * /x.sh >> /var/log/x.log 2>&1", "CR004", False),
        ("* * * * * flock -n /tmp/l /x.sh >> /var/log/x.log 2>&1", "CR004", False),
        ("0 3 * * * date +\\%F >> /var/log/x.log 2>&1", "CR002", False),
        ("0 3 * * * date +%F", "CR002", True),
        ("0 3 * * * /x.sh > /dev/null", "CR003", False),
        ("0 3 * * * /x.sh 2>/dev/null", "CR003", True),
        ("0 3 * * * /x.sh &>/dev/null", "CR003", True),
        ("0 3 * * * /x.sh 2>&1 | logger -t x", "CR003", False),
        ("0 3 * * * php artisan x >> /var/log/x.log 2>&1", "CR005", True),
        ("0 3 * * * cd /srv && ./x.sh >> /var/log/x.log 2>&1", "CR005", False),
        ("0 3 * * * scripts/x.sh >> /var/log/x.log 2>&1", "CR005", True),
        ("0 3 * * * $HOME/bin/x.sh >> /var/log/x.log 2>&1", "CR005", False),
        ("0 3 * * * source /etc/env; /x.sh >> /var/log/x.log 2>&1", "CR006", True),
        ("0 3 * * * cd /srv; ./x >> /var/log/x.log 2>&1", "CR009", True),
        ("0 3 * * * sudo /x.sh >> /var/log/x.log 2>&1", "CR007", True),
    ],
)
def test_job_checks(line, cid, present):
    assert (cid in ids(line + "\n")) is present


def test_path_and_shell_env_lines():
    assert "CR005" not in ids("PATH=/usr/local/bin:/usr/bin:/bin\n0 3 * * * php x >> /var/log/x.log 2>&1\n")
    assert "CR006" not in ids("SHELL=/bin/bash\n0 3 * * * [[ -f /x ]] && /x >> /var/log/x.log 2>&1\n")
    assert "CR014" in ids("PATH=~/bin:/usr/bin\n")
    res = check('MAILTO="ops@example.com"\n0 3 * * * /x.sh\n')
    assert res["env"]["MAILTO"] == "ops@example.com"
    assert [f["severity"] for f in res["findings"] if f["id"] == "CR003"] == ["info"]


def test_cli(tmp_path):
    bad = run_script(SKILL, SCRIPT, str(CRON / "bad.cron"), "--from", "2026-02-27 10:00")
    assert bad.returncode == 1 and "next: 2026-02-27 10:01" in bad.stdout and "CR002" in bad.stdout
    good = run_script(SKILL, SCRIPT, str(CRON / "good.cron"))
    assert good.returncode == 0 and "0 finding(s)" in good.stdout
    js = run_script(
        SKILL, SCRIPT, "-", "--json", "--next", "1", "--from", "2026-01-01 00:00", stdin="0 6 * * * /x >> /l 2>&1\n"
    )
    data = json.loads(js.stdout)
    assert data["jobs"][0]["next_runs"] == ["2026-01-01 06:00"] and js.returncode == 0
    assert run_script(SKILL, SCRIPT, str(CRON / "bad.cron"), "--fail-on", "high", "--json").returncode == 1
    assert run_script(SKILL, SCRIPT, str(tmp_path / "none.cron")).returncode == 2
    assert run_script(SKILL, SCRIPT, str(CRON / "good.cron"), "--from", "tomorrow").returncode == 2


# --------------------------------------------------------------------------- cron-wrapper.sh
def wrap(tmp_path, *args, env=None):
    base = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    return subprocess.run(
        ["sh", str(WRAPPER), "-l", str(tmp_path / "logs"), "-k", str(tmp_path / "locks"), *args],
        capture_output=True,
        text=True,
        timeout=30,
        env={**base, **(env or {})},
        check=False,
    )


def test_wrapper_success_is_quiet_and_logged(tmp_path):
    r = wrap(tmp_path, "-n", "hello", "--", "sh", "-c", "echo out; echo err >&2")
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    log = (tmp_path / "logs" / "hello.log").read_text()
    assert "[hello] start: sh -c" in log and "out\nerr\n" in log and "end: exit 0" in log


def test_wrapper_failure_reports_once(tmp_path):
    r = wrap(tmp_path, "-n", "fail", "--", "sh", "-c", "exit 3")
    assert r.returncode == 3 and "fail failed with exit 3" in r.stderr
    assert "end: exit 3" in (tmp_path / "logs" / "fail.log").read_text()


def test_wrapper_skips_when_locked(tmp_path):
    first = subprocess.Popen(
        [
            "sh",
            str(WRAPPER),
            "-l",
            str(tmp_path / "logs"),
            "-k",
            str(tmp_path / "locks"),
            "-n",
            "slow",
            "--",
            "sleep",
            "3",
        ],
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
    )
    try:
        for _ in range(50):
            if (tmp_path / "logs" / "slow.log").exists():
                break
            time.sleep(0.1)
        second = wrap(tmp_path, "-n", "slow", "--", "echo", "second")
        assert second.returncode == 0
        assert "skipped: previous run still holds" in (tmp_path / "logs" / "slow.log").read_text()
    finally:
        first.wait(timeout=10)
    third = wrap(tmp_path, "-n", "slow", "--", "echo", "third")  # lock released after the first run
    assert third.returncode == 0 and "third" in (tmp_path / "logs" / "slow.log").read_text()


def test_wrapper_usage_errors(tmp_path):
    assert wrap(tmp_path).returncode == 2
    assert wrap(tmp_path, "-n", "bad name", "--", "true").returncode == 2
    assert wrap(tmp_path, "-t", "5s", "--", "true").returncode == 2
    h = wrap(tmp_path, "-h")
    assert h.returncode == 0 and "Usage: cron-wrapper.sh" in h.stdout
    named = wrap(tmp_path, "--", "true")
    assert named.returncode == 0 and (tmp_path / "logs" / "true.log").exists()
