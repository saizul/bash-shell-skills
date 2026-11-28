import json
import shutil
import subprocess

import pytest

from conftest import FIXTURES, load_script, run_script

SKILL = "posix-sh-portability"
SCRIPT = "check_portability.py"
port = load_script(SKILL, SCRIPT)
SCRIPTS = FIXTURES / "scripts"


def ids(body: str, shebang: str = "#!/bin/sh", **kw) -> list[str]:
    return [f["id"] for f in port.check_text(f"{shebang}\n{body}\n", **kw)["findings"]]


def test_bad_fixture_covers_rules():
    res = port.check_text((SCRIPTS / "posix_bad.sh").read_text(), "posix_bad.sh")
    found = {f["id"] for f in res["findings"]}
    expected = {
        "PX001", "PX002", "PX003", "PX004", "PX006", "PX007", "PX008", "PX009", "PX010", "PX011",
        "PX012", "PX013", "PX014", "PX015", "PX016", "PX018", "PX022",
        "GNU001", "GNU002", "GNU003", "GNU004",
    }  # fmt: skip
    assert expected <= found, expected - found


def test_good_fixture_is_clean():
    assert port.check_text((SCRIPTS / "posix_good.sh").read_text(), "posix_good.sh")["findings"] == []


@pytest.mark.parametrize(
    "line,cid",
    [
        ("[[ -f x ]]", "PX001"),
        ('[ "$a" == b ]', "PX002"),
        ("test $a == b", "PX002"),
        ("function f { :; }", "PX003"),
        ("a=(1 2)", "PX004"),
        ('echo "${a[0]}"', "PX004"),
        ("declare -a xs", "PX004"),
        ("mapfile -t lines < f", "PX004"),
        ("t=$'\\t'", "PX005"),
        ("tr a b <<< x", "PX006"),
        ("cmd &> log", "PX007"),
        ("cmd |& tee log", "PX007"),
        ("source ./x", "PX008"),
        ("let i=i+1", "PX009"),
        ("(( i++ ))", "PX009"),
        ("diff <(a) <(b)", "PX010"),
        ("cp f{,.bak}", "PX011"),
        ("for i in {1..3}; do :; done", "PX011"),
        ('echo "${x:1:2}"', "PX012"),
        ("echo ${x: -1}", "PX012"),
        ('echo "${x//a/b}"', "PX012"),
        ("echo ${x,,}", "PX012"),
        ("echo ${!ref}", "PX012"),
        ('echo "$RANDOM"', "PX013"),
        ("[ $EUID -eq 0 ]", "PX013"),
        ("echo -e 'a\\n'", "PX014"),
        ("read -p 'x' y", "PX015"),
        ("read -r -s pw", "PX015"),
        ("f() { local x; }", "PX016"),
        ("pushd /tmp", "PX017"),
        ("shopt -s nullglob", "PX017"),
        ("trap 'x' ERR", "PX018"),
        ("set -o pipefail", "PX019"),
        ("set -E", "PX019"),
        ("printf -v x '%s' y", "PX020"),
        ("x=$(< file)", "PX021"),
        ("s+=x", "PX022"),
        ("which git", "PX023"),
        ("echo $[1+2]", "PX024"),
    ],
)
def test_bashisms(line, cid):
    assert cid in ids(line)


@pytest.mark.parametrize(
    "line",
    [
        '[ -n "$x" ] && [ "$x" = y ]',
        "f() { :; }",
        "x=$((x + 1))",
        'echo "${x:-1}" "${x:=d}" "${x:?m}" "${x:+a}" "${#x}" "${x#a}" "${x%%b}"',
        "echo '[[ in quotes ]] ${x//a/b} <<< &>'",
        "find . -exec rm {} +",
        "{ echo a; echo b; } > f",
        "trap 'rm -f x' EXIT INT TERM",
        "printf '%s\\n' x",
        "command -v git",
        ". ./lib.sh",
        "awk '{print $1}' f",
        "cmd > log 2>&1",
        "echo hi >&2",
        "# [[ comment ]] source x",
        "read -r line",
    ],
)
def test_portable_lines_not_reported(line):
    assert ids(line, gnu=False) == []


def test_heredoc_is_ignored():
    assert ids("cat <<EOF\n[[ x ]] ${a//b/c} source x\nEOF") == []


@pytest.mark.parametrize(
    "line,cid",
    [
        ("sed -i 's/a/b/' f", "GNU001"),
        ("sed -i '' 's/a/b/' f", "GNU001"),
        ("readlink -f x", "GNU002"),
        ("date -d yesterday", "GNU003"),
        ("date --date='1 day ago'", "GNU003"),
        ("grep -P '\\d' f", "GNU004"),
        ("grep -oP x f", "GNU004"),
        ("xargs -r rm < l", "GNU005"),
        ("stat -c %s f", "GNU006"),
        ("find . -printf '%p\\n'", "GNU007"),
        ("sort -V v.txt", "GNU008"),
        ("base64 -w0 f", "GNU009"),
        ("tac f", "GNU010"),
        ("timeout 5 cmd", "GNU010"),
        ('getopt -o ab: -- "$@"', "GNU011"),
        ("cp --parents a b", "GNU012"),
    ],
)
def test_gnu_options(line, cid):
    assert cid in ids(line, shebang="#!/bin/bash")


@pytest.mark.parametrize(
    "line", ["sed -i.bak 's/a/b/' f", "sed -E 's/a+/b/' f", "date -u +%s", "grep -E x f", "sort -n f"]
)
def test_gnu_negative(line):
    assert ids(line, shebang="#!/bin/bash") == []


def test_bash_scripts_skip_bashisms_unless_assumed():
    res = port.check_text("#!/usr/bin/env bash\n[[ -f x ]]\n")
    assert res["findings"] == [] and res["bashism_checks"] is False
    assert "PX001" in ids("[[ -f x ]]", shebang="#!/usr/bin/env bash", assume_sh=True)
    assert "PX001" in ids("[[ -f x ]]", shebang="#!/bin/dash")
    assert port.check_text("[[ -f x ]]\n")["bashism_checks"] is True  # no shebang: sh


def test_suppression():
    assert ids("local x  # portability: disable=PX016") == []


def test_cli(tmp_path):
    bad = run_script(SKILL, SCRIPT, str(SCRIPTS / "posix_bad.sh"))
    assert bad.returncode == 1 and "portable:" in bad.stdout
    good = run_script(SKILL, SCRIPT, str(SCRIPTS / "posix_good.sh"))
    assert good.returncode == 0 and "OK" in good.stdout
    (tmp_path / "b.sh").write_text("#!/bin/bash\n[[ x ]]\n")
    note = run_script(SKILL, SCRIPT, str(tmp_path / "b.sh"))
    assert note.returncode == 0 and "--assume-sh" in note.stdout
    js = run_script(SKILL, SCRIPT, str(SCRIPTS), "--json", "--no-gnu", "--ignore", "PX016")
    data = json.loads(js.stdout)
    assert js.returncode == 1
    for f in data["files"]:
        assert all(not x["id"].startswith("GNU") and x["id"] != "PX016" for x in f["findings"])
    info_only = run_script(SKILL, SCRIPT, "-", stdin="#!/bin/sh\nf() { local x; }\n")
    assert info_only.returncode == 0
    assert run_script(SKILL, SCRIPT, str(tmp_path / "missing.sh")).returncode == 2


@pytest.mark.skipif(not shutil.which("dash"), reason="dash not installed")
def test_good_fixture_parses_in_dash():
    r = subprocess.run(["dash", "-n", str(SCRIPTS / "posix_good.sh")], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
