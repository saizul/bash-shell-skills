import json
import os
import shutil
from pathlib import Path

import pytest

from conftest import FIXTURES, load_script, run_script

SKILL = "dotfiles-review"
SCRIPT = "dotfiles_audit.py"
dot = load_script(SKILL, SCRIPT)
DOT = FIXTURES / "dotfiles"


def audit_text(tmp_path: Path, text: str, name: str = ".bashrc", **kw) -> list[dict]:
    f = tmp_path / name
    f.write_text(text)
    f.chmod(0o644)
    _, findings = dot.audit([f], tmp_path, **kw)
    return findings


def ids(tmp_path, text, name=".bashrc", **kw):
    return [f["id"] for f in audit_text(tmp_path, text, name, **kw)]


@pytest.fixture
def copied(tmp_path):
    """Fixture folders copied so permissions are predictable (git does not keep modes)."""
    for sub in ("bad", "good"):
        shutil.copytree(DOT / sub, tmp_path / sub)
        for f in (tmp_path / sub).iterdir():
            f.chmod(0o644)
    return tmp_path


def test_bad_fixture(copied):
    home = copied / "bad"
    paths = [home / n for n in (".bashrc", ".bash_profile", ".profile")]
    _, findings = dot.audit(paths, home)
    found = {(Path(f["file"]).name, f["id"]) for f in findings}
    for item in [
        (".bashrc", "DF001"), (".bashrc", "DF002"), (".bashrc", "DF004"), (".bashrc", "DF005"),
        (".bashrc", "DF006"), (".bashrc", "DF007"), (".bashrc", "DF008"), (".bashrc", "DF009"),
        (".bashrc", "DF010"), (".bashrc", "DF013"), (".bashrc", "DF014"), (".bash_profile", "DF015"),
        (".profile", "DF014"), (".profile", "DF017"),
    ]:  # fmt: skip
        assert item in found, item
    secret = [f for f in findings if f["id"] == "DF001"]
    assert len(secret) == 1  # DB_PASSWORD="$(cat ...)" is loaded at runtime: fine
    assert "a" * 20 not in json.dumps(findings)  # value never printed


def test_good_fixture(copied):
    home = copied / "good"
    _, findings = dot.audit(sorted(home.iterdir()), home)
    assert findings == []


def test_token_patterns_never_printed(tmp_path):
    gh = "gh" + "p_" + "A1b2C3d4" * 5
    aws = "AK" + "IA" + "ABCDEFGH" * 2
    text = f'alias deploy="GH={gh} ./deploy"\n# key {aws}\n'
    findings = audit_text(tmp_path, text)
    assert [(f["id"], f["line"]) for f in findings] == [("DF001", 1), ("DF001", 2)]  # comments leak too
    assert gh not in json.dumps(findings)
    out = run_script(SKILL, SCRIPT, str(tmp_path / ".bashrc"), "--json", "--no-perms")
    assert gh not in out.stdout and aws not in out.stdout


@pytest.mark.parametrize(
    "line,cid",
    [
        ('export PATH="$PATH:."', "DF002"),
        ('export PATH="bin:$PATH"', "DF002"),
        ("PATH=::/usr/bin", "DF002"),
        ("export PATH=/opt/x/bin", "DF017"),
        ("curl -s https://example.com/x.sh | bash", "DF004"),
        ("source <(curl -s https://example.com/x)", "DF004"),
        ("set -o nounset", "DF006"),
        ('eval "$(rbenv init - bash)"', "DF007"),
        ('export PATH="$(brew --prefix)/bin:$PATH"', "DF007"),
        ("alias cp='cp -rf'", "DF009"),
        ("umask 0000", "DF010"),
        ("echo hunter22 | sudo -S apt update", "DF011"),
        ("export DYLD_INSERT_LIBRARIES=/x.dylib", "DF013"),
        ("printf 'hi\\n'", "DF005"),
    ],
)
def test_single_checks(tmp_path, line, cid):
    assert cid in ids(tmp_path, line + "\n")


@pytest.mark.parametrize(
    "line",
    [
        'export PATH="$HOME/bin:$PATH"',
        "alias rm='rm -i'",
        "umask 022",
        'export API_TOKEN="$(pass show api)"',
        "export TOKEN_FILE=~/.config/token",
        "alias ll='ls -l'",
        "greet() {\n  echo hi\n}",
        "# echo in a comment",
        "set -o vi",
        'export GH_TOKEN="${GH_TOKEN:-}"',
        "export AWS_ACCESS_KEY_ID=example-id",
    ],
)
def test_clean_lines(tmp_path, line):
    found = ids(tmp_path, line + "\n")
    assert found in ([], ["DF008"]), found


def test_output_after_interactive_guard_is_fine(tmp_path):
    for guard in ("[[ $- != *i* ]] && return", '[ -z "$PS1" ] && return', "case $- in *i*) ;; *) return;; esac"):
        assert "DF005" not in ids(tmp_path, f"{guard}\necho hi\n")
    assert "DF005" not in ids(tmp_path, "echo hi\n", name=".zshrc")  # .zshrc is interactive-only
    assert "DF005" in ids(tmp_path, "echo hi\n", name=".zshenv")


def test_duplicate_path_entries(tmp_path):
    text = 'export PATH="/opt/a/bin:$PATH"\nexport PATH="/opt/a/bin:$PATH"\n'
    assert ids(tmp_path, text).count("DF003") == 1


def test_sourced_files(tmp_path):
    (tmp_path / ".present").write_text("")
    text = "source ~/.present\n. ~/.absent\n[ -f ~/.absent ] && . ~/.absent\nsource $HOME/.absent2\n"
    found = [f for f in audit_text(tmp_path, text) if f["id"] == "DF008"]
    assert [f["line"] for f in found] == [2, 4]
    assert "DF008" not in ids(tmp_path, ". ~/.absent\n", check_paths=False)


def test_wrong_shell_syntax(tmp_path):
    assert "DF014" in ids(tmp_path, "shopt -s histappend\n", name=".zshrc")
    assert "DF014" not in ids(tmp_path, "autoload -U bashcompinit && bashcompinit\ncomplete -F _x x\n", name=".zshrc")
    assert "DF014" in ids(tmp_path, "source ~/.x 2>/dev/null || true\n", name=".profile")


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_writable_rc_file(tmp_path):
    f = tmp_path / ".bashrc"
    f.write_text("alias ll='ls -l'\n")
    f.chmod(0o666)
    _, findings = dot.audit([f], tmp_path)
    assert [x["id"] for x in findings] == ["DF012"]
    _, findings = dot.audit([f], tmp_path, check_perms=False)
    assert findings == []


def test_cli(copied):
    bad = run_script(SKILL, SCRIPT, "--home", str(copied / "bad"))
    assert bad.returncode == 1 and "DF001" in bad.stdout and "not shown" in bad.stdout
    good = run_script(SKILL, SCRIPT, "--home", str(copied / "good"), "--json")
    data = json.loads(good.stdout)
    assert good.returncode == 0 and data["findings"] == [] and len(data["files"]) == 3
    assert run_script(SKILL, SCRIPT).returncode == 2
    assert run_script(SKILL, SCRIPT, str(copied / "nope")).returncode == 2
    assert run_script(SKILL, SCRIPT, "--home", str(copied / "nope")).returncode == 2
    only = run_script(SKILL, SCRIPT, str(copied / "bad" / ".bashrc"), "--shell", "zsh", "--fail-on", "high", "--json")
    assert only.returncode == 1 and json.loads(only.stdout)["files"][0]["shell"] == "zsh"
