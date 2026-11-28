import json
import shutil
import subprocess

import pytest

from conftest import FIXTURES, SKILLS, load_script, run_script

SKILL = "task-runner-review"
SCRIPT = "taskfile_lint.py"
tl = load_script(SKILL, SCRIPT)
TASKS = FIXTURES / "taskfiles"
ASSETS = SKILLS / SKILL / "assets"


def make_ids(text: str) -> list[str]:
    return [f["id"] for f in tl.lint_make(text)]


def just_ids(text: str) -> list[str]:
    return [f["id"] for f in tl.lint_just(text)]


HEADER = ".PHONY: help\nhelp:\n\t@echo help\n"


def test_bad_makefile():
    found = {(f["line"], f["id"]) for f in tl.lint_make((TASKS / "bad" / "Makefile").read_text())}
    for item in [
        (3, "MK015"), (5, "MK002"), (5, "MK008"), (6, "MK005"), (9, "MK003"), (11, "MK009"), (14, "MK001"),
        (17, "MK010"), (18, "MK004"), (21, "MK006"), (22, "MK009"), (25, "MK011"), (27, "MK007"),
    ]:  # fmt: skip
        assert item in found, item


def test_bad_justfile():
    found = {(f["line"], f["id"]) for f in tl.lint_just((TASKS / "bad" / "justfile").read_text())}
    for item in [
        (1, "JF004"),
        (4, "JF006"),
        (5, "JF007"),
        (7, "JF003"),
        (10, "JF002"),
        (16, "JF008"),
        (16, "JF001"),
        (20, "JF005"),
    ]:
        assert item in found, item


@pytest.mark.parametrize("path", [TASKS / "good" / "Makefile", ASSETS / "Makefile"])
def test_clean_makefiles(path):
    assert tl.lint_make(path.read_text()) == []


@pytest.mark.parametrize("path", [TASKS / "good" / "justfile", ASSETS / "justfile"])
def test_clean_justfiles(path):
    assert tl.lint_just(path.read_text()) == []


@pytest.mark.parametrize(
    "body,cid,present",
    [
        ("x:\n\techo $$HOME\n", "MK009", False),
        ("x:\n\techo $(HOME) $@ $< $^ $*\n", "MK009", False),
        ("x:\n\techo ${HOME}\n", "MK009", False),
        ("x:\n\techo $HOME\n", "MK009", True),
        ("x:\n\tcd sub && make\n", "MK004", True),
        ("x:\n\t$(MAKE) -C sub\n", "MK004", False),
        ("x:\n\tcd sub\n", "MK003", False),  # a lone cd as the last line is harmless
        ("x:\n\tcd sub \\\n\t  && ls\n\tpwd\n", "MK003", False),
        ("x:\n\trm -rf ./$(OUT)\n", "MK005", False),
        ("x:\n\trm -rf $(OUT)\n", "MK005", True),
        ('x:\n\trm -rf "${OUT}"/*\n', "MK005", True),
        ("x:\n\t$(if $(OUT),,$(error empty)) rm -rf $(OUT)\n", "MK005", False),
        ("x:\n\trm -f $(OUT)\n", "MK005", False),
        ("x:\n\tif [[ -f a ]]; then :; fi\n", "MK006", True),
        ("SHELL := /bin/bash\nx:\n\tif [[ -f a ]]; then :; fi\n", "MK006", False),
        ("x:\n\techo {a,b}\n", "MK006", True),
        ("x:\n\tsudo make install\n", "MK011", True),
        ("x:\n\tcurl -s https://example.com/i | sh\n", "MK010", True),
        (".ONESHELL:\nx:\n\tfalse\n\ttrue\n", "MK014", True),
        (".ONESHELL:\n.SHELLFLAGS := -ec\nx:\n\tfalse\n", "MK014", False),
        (".ONESHELL:\n.SHELLFLAGS := -ec\nx:\n\tcd sub\n\tls\n", "MK003", False),
        ("V := $(shell date)\n", "MK015", False),
        (".RECIPEPREFIX = >\nx:\n> echo hi\n", "MK001", False),
        ("x:\n    echo hi\n", "MK001", True),
        ("x: y\nifeq ($(A),1)\n\techo a\nelse\n\techo b\nendif\n", "MK001", False),
        ("define BODY\n  not a recipe: line\nendef\n", "MK001", False),
        ("x: VAR := 1\nx:\n\techo $(VAR)\n", "MK002", False),
        ("out/app.bin: src.c\n\tcc -o $@ $<\n", "MK007", True),
        (".DELETE_ON_ERROR:\nout/app.bin: src.c\n\tcc -o $@ $<\n", "MK007", False),
        ("x: ; @echo inline $HOME\n", "MK009", True),
    ],
)
def test_make_checks(body, cid, present):
    assert (cid in make_ids(HEADER + body)) is present


def test_phony_and_default_goal():
    assert make_ids("test:\n\tgo test\n").count("MK002") == 1
    assert "MK002" not in make_ids(".PHONY: test\ntest:\n\tgo test\n")
    assert "MK008" in make_ids("deploy:\n\t./deploy\n")
    assert "MK008" not in make_ids(".DEFAULT_GOAL := help\n.PHONY: deploy help\ndeploy:\n\t./d\nhelp:\n\t@echo\n")
    assert [f["severity"] for f in tl.lint_make("all:\n\techo\n") if f["id"] == "MK008"] == ["info"]


@pytest.mark.parametrize(
    "body,cid,present",
    [
        ("default:\n    @just --list\nx:\n    cd sub\n    ls\n", "JF007", True),
        ("default:\n    @just --list\nx:\n    cd sub && ls\n", "JF007", False),
        ("default:\n    @just --list\nx:\n    #!/bin/sh\n    cd sub\n    ls\n", "JF007", False),
        ("default:\n    @just --list\nx:\n    #!/usr/bin/env bash\n    set -eu\n    ls\n", "JF002", False),
        ("default:\n    @just --list\nx:\n    #!/usr/bin/env python3\n    print(1)\n", "JF002", False),
        ('set shell := ["bash", "-c"]\ndefault:\n    @just --list\nx:\n    [[ -f a ]] && ls\n', "JF001", False),
        ("default:\n    @just --list\nx dir:\n    rm -rf {{dir}}\n", "JF003", True),
        ("default:\n    @just --list\nx dir:\n    rm -rf ./{{dir}}\n", "JF003", False),
        ("set dotenv-load := false\ndefault:\n    @just --list\n", "JF004", False),
        ("clean:\n    rm -rf ./b\n", "JF006", True),
        ("x:\n    echo\ndefault:\n    @just --list\n", "JF006", False),
        (
            "alias b := build\nbuild_dir := 'b'\nexport X := '1'\n[private]\ndefault:\n    @just --list\n",
            "JF006",
            False,
        ),
    ],
)
def test_just_checks(body, cid, present):
    assert (cid in just_ids(body)) is present


def test_destructive_first_recipe_is_medium():
    sev = [f["severity"] for f in tl.lint_just("deploy:\n    ./deploy\n") if f["id"] == "JF006"]
    assert sev == ["medium"]


def test_detect_type():
    assert tl.detect_type("justfile") == "just" and tl.detect_type("x/.justfile") == "just"
    assert tl.detect_type("tasks.just") == "just" and tl.detect_type("Makefile") == "make"
    assert tl.detect_type("rules.mk") == "make"


def test_cli(tmp_path):
    bad = run_script(SKILL, SCRIPT, str(TASKS / "bad"))
    assert bad.returncode == 1 and "Makefile (make)" in bad.stdout and "justfile (just)" in bad.stdout
    good = run_script(SKILL, SCRIPT, str(TASKS / "good"), "--json")
    data = json.loads(good.stdout)
    assert good.returncode == 0 and len(data["files"]) == 2 and data["failing"] == 0
    f = tmp_path / "build.inc"
    f.write_text("test:\n\tgo test\n")
    forced = run_script(SKILL, SCRIPT, str(f), "--type", "make", "--json", "--ignore", "MK002")
    assert forced.returncode == 0 and all(x["id"] != "MK002" for x in json.loads(forced.stdout)["files"][0]["findings"])
    assert run_script(SKILL, SCRIPT, str(tmp_path / "empty_dir_missing")).returncode == 2
    (tmp_path / "d").mkdir()
    assert run_script(SKILL, SCRIPT, str(tmp_path / "d")).returncode == 2


@pytest.mark.skipif(not shutil.which("make"), reason="make not installed")
def test_real_make_agrees(tmp_path):
    bad = subprocess.run(
        ["make", "-n", "-f", str(TASKS / "bad" / "Makefile"), "test"], capture_output=True, text=True, check=False
    )
    assert bad.returncode != 0 and "missing separator" in bad.stderr
    shutil.copy(ASSETS / "Makefile", tmp_path / "Makefile")
    help_ = subprocess.run(["make", "-C", str(tmp_path)], capture_output=True, text=True, check=False)
    assert help_.returncode == 0 and "clean" in help_.stdout
    empty = subprocess.run(
        ["make", "-C", str(tmp_path), "clean", "BUILD_DIR="], capture_output=True, text=True, check=False
    )
    assert empty.returncode != 0 and "BUILD_DIR is empty" in empty.stderr


@pytest.mark.skipif(not shutil.which("just"), reason="just not installed")
def test_real_just_accepts_starter(tmp_path):
    shutil.copy(ASSETS / "justfile", tmp_path / "justfile")
    r = subprocess.run(["just", "--list"], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert r.returncode == 0 and "release" in r.stdout
