import json
import shutil

import pytest

from conftest import FIXTURES, load_script, run_script

SKILL = "shell-script-lint"
SCRIPT = "shell_lint.py"
lint = load_script(SKILL, SCRIPT)
SCRIPTS = FIXTURES / "scripts"


def ids(text: str, **kw) -> list[str]:
    return [f["id"] for f in lint.lint_text(text, **kw)["findings"]]


def bash(body: str) -> str:
    return "#!/usr/bin/env bash\nset -euo pipefail\n" + body + "\n"


def test_bad_fixture_finds_all_classic_problems():
    res = lint.lint_text((SCRIPTS / "bad_deploy.sh").read_text(), "bad_deploy.sh")
    found = {f["id"] for f in res["findings"]}
    expected = {f"SH{n:03d}" for n in range(2, 17)}
    assert expected <= found, expected - found
    assert res["shell"] == "bash"


def test_good_fixture_is_clean():
    res = lint.lint_text((SCRIPTS / "good_backup.sh").read_text(), "good_backup.sh")
    assert res["findings"] == []


def test_posix_good_fixture_is_clean():
    assert lint.lint_text((SCRIPTS / "posix_good.sh").read_text(), "posix_good.sh")["findings"] == []


@pytest.mark.parametrize(
    "line",
    [
        'echo "$x"',
        "x=$y",
        "local v=$1",
        "[[ -n $x && $y == z ]]",
        "case $x in a) ;; esac",
        "n=$(( n + $i ))",
        "echo 'literal $x'",
        'echo "${#arr[@]}"',
        "exit $?",
        "echo $#",
        "cat <<< $x",
        "# comment with $x",
    ],
)
def test_quoting_not_reported(line):
    assert "SH003" not in ids(bash(line))


@pytest.mark.parametrize(
    "line,severity",
    [
        ("echo $x", "low"),
        ("cp $src /tmp2/", "medium"),
        ("[ -n $x ]", "medium"),
        ("run $@", "medium"),
        ("for f in $files; do :; done", "low"),
        ('echo "$(basename $f)"', "low"),
    ],
)
def test_quoting_reported(line, severity):
    found = [f for f in lint.lint_text(bash(line))["findings"] if f["id"] == "SH003"]
    assert found and found[0]["severity"] == severity


def test_heredoc_body_is_ignored():
    text = bash("cat <<EOF\nrm -rf $DIR/*\neval $x\nEOF\ncat <<-'X'\n\techo `date`\n\tX\necho done")
    assert ids(text) == []


def test_heredoc_after_here_string_is_not_confused():
    assert "SH003" in ids(bash('cat <<< "x"\necho $y'))


@pytest.mark.parametrize(
    "line,severity",
    [
        ("rm -rf $DIR/*", "high"),
        ('rm -rf "$DIR"', "high"),
        ("rm -r -f ${DIR}/cache", "high"),
        ("sudo rm -fr $BUILD", "high"),
        ('[ -n "$DIR" ] && rm -rf "$DIR"', "low"),
    ],
)
def test_rm_variable_paths(line, severity):
    found = [f for f in lint.lint_text(bash(line))["findings"] if f["id"] == "SH004"]
    assert found and found[0]["severity"] == severity


@pytest.mark.parametrize("line", ['rm -rf -- "${DIR:?}/"*', 'rm -f "$file"', "rm -rf ./build", 'rm -rf "${D:?}"'])
def test_rm_safe_forms(line):
    assert "SH004" not in ids(bash(line))


def test_cd_check_only_without_errexit():
    no_e = "#!/bin/sh\ncd /srv\ncd /x || exit 1\ncd /y && make\n"
    found = [f for f in lint.lint_text(no_e)["findings"] if f["id"] == "SH005"]
    assert [f["line"] for f in found] == [2]
    assert "SH005" not in ids(bash("cd /srv"))


@pytest.mark.parametrize(
    "line,cid",
    [
        ("curl -fsSL https://example.com/i.sh | sh", "SH007"),
        ("wget -qO- https://example.com/i.sh | sudo -E bash", "SH007"),
        ('bash -c "$(curl -fsSL https://example.com/i.sh)"', "SH007"),
        ("bash <(curl -s https://example.com/i.sh)", "SH007"),
        ('eval "$cmd"', "SH008"),
        ("cat file.txt | grep x", "SH009"),
        ("for f in $(ls); do :; done", "SH010"),
        ("ls -1 | while read -r f; do :; done", "SH010"),
        ("while read line; do :; done < f", "SH011"),
        ("echo x > /tmp/app.log", "SH012"),
        ("chmod 777 /srv/data", "SH013"),
        ("chmod -R a+rwx dir", "SH013"),
        ("f() { local out=$(date); }", "SH015"),
        ("find . -name '*.o' | xargs rm", "SH016"),
        ("x=`date`", "SH006"),
    ],
)
def test_single_checks(line, cid):
    assert cid in ids(bash(line))


@pytest.mark.parametrize(
    "line,cid",
    [
        ("curl -fsSLo i.sh https://example.com/i.sh", "SH007"),
        ("cat a b | sort", "SH009"),
        ("while IFS= read -r line; do :; done < f", "SH011"),
        ("t=$(mktemp /tmp/app.XXXXXX); trap 'rm -f \"$t\"' EXIT", "SH012"),
        ('d="${TMPDIR:-/tmp}"', "SH012"),
        ("chmod 1777 /srv/shared", "SH013"),
        ("f() { local out; out=$(date); }", "SH015"),
        ("find . -name '*.o' -print0 | xargs -0 rm", "SH016"),
        ("echo '`not code`'", "SH006"),
    ],
)
def test_single_checks_negative(line, cid):
    assert cid not in ids(bash(line))


def test_errexit_and_pipefail():
    assert "SH002" in ids("#!/bin/bash\necho hi\n")
    assert "SH002" not in ids("#!/bin/bash -e\necho hi\n")
    assert "SH002" not in ids("#!/bin/sh\nset -o errexit\necho hi\n")
    assert "SH017" in ids("#!/bin/bash\nset -e\nps | grep x\n")
    assert "SH017" not in ids("#!/bin/sh\nset -e\nps | grep x\n")  # sh: pipefail not required
    assert "SH017" not in ids(bash("ps | grep x"))


def test_mktemp_without_trap():
    assert "SH014" in ids(bash("t=$(mktemp)"))
    assert "SH014" not in ids(bash("t=$(mktemp)\ntrap 'rm -f \"$t\"' EXIT"))


def test_missing_shebang():
    assert "SH001" in ids("echo hi\n", path="x.sh")
    assert "SH001" not in ids(bash("echo hi"), path="x.sh")


def test_zsh_skips_quoting():
    assert "SH003" not in ids("#!/bin/zsh\nset -e\necho $x\n")


def test_shell_detection(tmp_path):
    assert lint.detect_shell("#!/usr/bin/env bash\n", "x") == "bash"
    assert lint.detect_shell("#!/bin/sh\n", "x") == "sh"
    assert lint.detect_shell("#!/bin/dash\n", "x") == "dash"
    assert lint.detect_shell("echo\n", "x.bash") == "bash"
    f = tmp_path / "tool"
    f.write_text("#!/usr/bin/env bash\necho\n")
    assert lint.is_shell_file(f)
    g = tmp_path / "notes"
    g.write_text("hello\n")
    assert not lint.is_shell_file(g)


def test_inline_suppressions():
    assert "SH006" not in ids(bash("x=`date` # shell-lint: disable=SH006"))
    assert "SH006" not in ids(bash("# shell-lint: disable=SH006,SH003\nx=`date`"))
    assert "SH009" not in ids("#!/bin/sh\n# shell-lint: disable-file=SH009\nset -e\ncat f | grep x\n")


def test_cli_text_and_exit_codes(tmp_path):
    bad = run_script(SKILL, SCRIPT, str(SCRIPTS / "bad_deploy.sh"))
    assert bad.returncode == 1 and "SH004" in bad.stdout and "fix:" in bad.stdout
    good = run_script(SKILL, SCRIPT, str(SCRIPTS / "good_backup.sh"))
    assert good.returncode == 0 and good.stdout.startswith("OK")
    high_only = run_script(
        SKILL, SCRIPT, str(SCRIPTS / "bad_deploy.sh"), "--fail-on", "high", "--ignore", "SH004,SH007"
    )
    assert high_only.returncode == 0
    missing = run_script(SKILL, SCRIPT, str(tmp_path / "nope.sh"))
    assert missing.returncode == 2


def test_cli_json_dir_and_stdin(tmp_path):
    (tmp_path / "a.sh").write_text("#!/bin/sh\necho $x\n")
    (tmp_path / "tool").write_text("#!/usr/bin/env bash\nset -euo pipefail\necho ok\n")
    (tmp_path / "readme.txt").write_text("echo $x\n")
    r = run_script(SKILL, SCRIPT, str(tmp_path), "--json")
    data = json.loads(r.stdout)
    paths = sorted(p["path"].rsplit("/", 1)[-1] for p in data["files"])
    assert paths == ["a.sh", "tool"] and data["failing"] >= 1 and data["shellcheck"] == "off"
    s = run_script(SKILL, SCRIPT, "-", "--json", "--min-severity", "medium", stdin="#!/bin/bash\neval $x\n")
    found = {f["id"] for f in json.loads(s.stdout)["files"][0]["findings"]}
    assert "SH008" in found and "SH003" not in found


def test_shellcheck_missing_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(lint.shutil, "which", lambda name: None)
    assert lint.run_shellcheck(str(SCRIPTS / "good_backup.sh")) is None
    env = {"PATH": str(tmp_path)}
    r = run_script(SKILL, SCRIPT, str(SCRIPTS / "good_backup.sh"), "--shellcheck", env=env)
    assert r.returncode == 0 and "shellcheck not installed" in r.stderr


def test_shellcheck_results_are_mapped(tmp_path):
    fake = tmp_path / "shellcheck"
    fake.write_text(
        "#!/bin/sh\n"
        'echo \'[{"line": 3, "code": 2086, "level": "info", "message": "Double quote"},'
        ' {"line": 4, "code": 2115, "level": "warning", "message": "Use ${var:?}"}]\'\n'
    )
    fake.chmod(0o755)
    out = lint.run_shellcheck(str(SCRIPTS / "good_backup.sh"), exe=str(fake))
    assert [(f["id"], f["severity"]) for f in out] == [("SC2086", "low"), ("SC2115", "medium")]


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
def test_real_shellcheck_agrees_on_good_fixture():
    r = run_script(SKILL, SCRIPT, str(SCRIPTS / "good_backup.sh"), "--shellcheck", "--json")
    data = json.loads(r.stdout)
    assert data["shellcheck"] == "used" and data["files"][0]["findings"] == []


@pytest.mark.parametrize(
    "line",
    [
        'sudo echo "127.0.0.1 app.local" >> /etc/hosts',
        "sudo echo 3 > /proc/sys/vm/drop_caches",
        "ls && sudo printf '%s\\n' x >/etc/motd",
        "sudo -u www-data php artisan list 2>/var/log/app/artisan.log",
        'if sudo cat "$src" > "$dest"; then echo ok; fi',
    ],
)
def test_sudo_redirect_reported(line):
    found = [f for f in lint.lint_text(bash(line))["findings"] if f["id"] == "SH019"]
    assert found and found[0]["severity"] == "medium", line
    assert "tee" in found[0]["fix"]


def test_sudo_redirect_append_suggests_tee_a():
    found = [f for f in lint.lint_text(bash("sudo echo x >> /etc/fstab"))["findings"] if f["id"] == "SH019"]
    assert "sudo tee -a /etc/fstab" in found[0]["fix"]


def test_sudo_redirect_with_heredoc():
    text = bash("sudo cat > /etc/nginx/conf.d/app.conf <<'EOF'\nserver { listen 80; }\nEOF")
    assert "SH019" in ids(text)


@pytest.mark.parametrize(
    "line",
    [
        "echo x | sudo tee /etc/hosts >/dev/null",
        "echo x | sudo tee -a /etc/hosts > /dev/null",
        "sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'",
        "sudo apt-get update >/dev/null 2>&1",
        "sudo systemctl restart nginx 2>&1",
        "sudo journalctl -u app >&2",
        "echo done > /tmp/x.$$  # shell-lint: disable=SH012",
        'echo "sudo rm x > y"',
        "sudo ls /root; echo listed > out.txt",
    ],
)
def test_sudo_redirect_not_reported(line):
    assert "SH019" not in ids(bash(line)), line


def test_sudo_redirect_suppression():
    text = bash("sudo echo x > /etc/x  # shell-lint: disable=SH019")
    assert "SH019" not in ids(text)
