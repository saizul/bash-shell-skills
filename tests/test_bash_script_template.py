import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from conftest import SKILLS, load_script, run_script

SKILL = "bash-script-template"
SCRIPT = "new_script.py"
gen = load_script(SKILL, SCRIPT)
lint = load_script("shell-script-lint", "shell_lint.py")
port = load_script("posix-sh-portability", "check_portability.py")

FULL = [
    "--name", "sync-photos", "--desc", "Copy new photos",
    "--arg", "src:source folder", "--arg", "dest:target folder",
    "--option", "exclude:glob to skip", "--flag", "delete:remove extras",
]  # fmt: skip


def generate(tmp_path, *extra, name="tool.sh"):
    out = tmp_path / name
    r = run_script(SKILL, SCRIPT, *FULL, *extra, "--output", str(out))
    assert r.returncode == 0, r.stderr
    return out


def sh(interp, script, *args, env=None):
    full_env = dict(os.environ, **(env or {}))
    return subprocess.run(
        [interp, str(script), *args], capture_output=True, text=True, timeout=30, env=full_env, check=False
    )


@pytest.mark.parametrize("posix", [False, True])
def test_generated_script_is_lint_clean(tmp_path, posix):
    extra = ("--posix",) if posix else ()
    out = generate(tmp_path, *extra, "--lock")
    text = out.read_text()
    res = lint.lint_text(text, str(out))
    assert res["findings"] == [], res["findings"]
    if posix:
        assert text.startswith("#!/bin/sh\n")
        assert port.check_text(text, str(out))["findings"] == []
    else:
        assert "set -Eeuo pipefail" in text
    assert os.access(out, os.X_OK)


@pytest.mark.parametrize("posix", [False, True])
def test_generated_script_runs(tmp_path, posix):
    interp = "sh" if posix else "bash"
    out = generate(tmp_path, *(("--posix",) if posix else ()))
    syntax = subprocess.run([interp, "-n", str(out)], capture_output=True, text=True, check=False)
    assert syntax.returncode == 0, syntax.stderr

    help_ = sh(interp, out, "--help")
    assert help_.returncode == 0 and "Usage:" in help_.stdout and "--exclude VALUE" in help_.stdout

    missing = sh(interp, out, "only-one")
    assert missing.returncode == 2 and "expected 2 argument(s)" in missing.stderr

    unknown = sh(interp, out, "--bogus", "a", "b")
    assert unknown.returncode == 2 and "unknown option: --bogus" in unknown.stderr

    no_value = sh(interp, out, "--exclude")
    assert no_value.returncode == 2 and "needs a value" in no_value.stderr

    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    dry = sh(interp, out, "-n", "-v", "--exclude=*.tmp", "--delete", "my src", "dest", env={"TMPDIR": str(tmpdir)})
    assert dry.returncode == 0, dry.stderr
    assert "[dry-run]" in dry.stderr and "src: my src" in dry.stderr and "exclude=*.tmp" in dry.stderr
    assert dry.stdout == ""
    assert list(tmpdir.iterdir()) == []  # temp dir removed by the EXIT trap

    real = sh(interp, out, "--quiet", "a", "b", env={"TMPDIR": str(tmpdir)})
    assert real.returncode == 0 and real.stderr == ""
    assert list(tmpdir.iterdir()) == []


@pytest.mark.parametrize("posix", [False, True])
def test_mkdir_lock_blocks_second_instance(tmp_path, posix):
    if not posix and shutil.which("flock"):
        pytest.skip("bash uses flock(1) here; covered by test_lock_with_flock")
    lock_file = tmp_path / "held.lock"
    (tmp_path / "held.lock.d").mkdir()  # another instance holds the mkdir lock
    out = generate(tmp_path, *(("--posix",) if posix else ()), "--lock")
    r = sh("sh" if posix else "bash", out, "a", "b", env={"LOCK_FILE": str(lock_file)})
    assert r.returncode == 1 and "another instance is running" in r.stderr
    assert (tmp_path / "held.lock.d").is_dir()  # the other instance's lock is not removed


@pytest.mark.skipif(not shutil.which("flock"), reason="flock(1) not installed")
def test_lock_with_flock(tmp_path):
    out = generate(tmp_path, "--lock")
    lock_file = tmp_path / "x.lock"
    with subprocess.Popen(["flock", str(lock_file), "sleep", "3"]) as holder:
        try:
            time.sleep(0.5)
            r = sh("bash", out, "a", "b", env={"LOCK_FILE": str(lock_file)})
            assert r.returncode == 1 and "another instance" in r.stderr
        finally:
            holder.kill()


def test_minimal_script_without_arguments(tmp_path):
    out = tmp_path / "plain.sh"
    assert run_script(SKILL, SCRIPT, "--name", "plain", "-o", str(out)).returncode == 0
    assert sh("bash", out).returncode == 0
    extra = sh("bash", out, "surprise")
    assert extra.returncode == 2 and "unexpected argument" in extra.stderr


def test_stdout_mode_and_json_summary(tmp_path):
    r = run_script(SKILL, SCRIPT, "--name", "x", "--arg", "file")
    assert r.returncode == 0 and r.stdout.startswith("#!/usr/bin/env bash")
    out = tmp_path / "x.sh"
    js = run_script(SKILL, SCRIPT, *FULL, "--lock", "--json", "-o", str(out))
    data = json.loads(js.stdout)
    assert data["arguments"] == ["src", "dest"] and data["options"] == ["exclude"] and data["lock"] is True


def test_refuses_overwrite_and_bad_names(tmp_path):
    out = tmp_path / "x.sh"
    out.write_text("keep me")
    r = run_script(SKILL, SCRIPT, "--name", "x", "-o", str(out))
    assert r.returncode == 2 and out.read_text() == "keep me"
    assert run_script(SKILL, SCRIPT, "--name", "x", "-o", str(out), "--force").returncode == 0
    assert run_script(SKILL, SCRIPT, "--name", "Bad_Name").returncode == 2
    assert run_script(SKILL, SCRIPT, "--name", "x", "--flag", "help").returncode == 2
    assert run_script(SKILL, SCRIPT, "--name", "x", "--arg", "a", "--option", "a").returncode == 2
    assert run_script(SKILL, SCRIPT, "--name", "x", "--desc", "costs $5").returncode == 2
    with pytest.raises(ValueError):
        gen.parse_spec("Not Valid:help")
    assert gen.parse_spec("dry-target") == ("dry-target", "dry target")
    assert gen.var("dry-target") == "DRY_TARGET"


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
@pytest.mark.parametrize("posix", [False, True])
def test_shellcheck_clean(tmp_path, posix):
    out = generate(tmp_path, *(("--posix",) if posix else ()), "--lock")
    r = subprocess.run(["shellcheck", str(out)], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout


@pytest.mark.skipif(not shutil.which("dash"), reason="dash not installed")
def test_posix_version_runs_in_dash(tmp_path):
    out = generate(tmp_path, "--posix")
    r = sh("dash", out, "-n", "a", "b")
    assert r.returncode == 0 and "[dry-run]" in r.stderr


def test_script_is_importable_without_side_effects():
    assert (SKILLS / SKILL / "scripts" / SCRIPT).read_text().startswith("#!/usr/bin/env python3")
    assert sys.modules[gen.__name__] is gen
