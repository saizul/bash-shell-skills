import json
import os
import time
from pathlib import Path

import pytest

from conftest import load_script, run_script

SKILL = "safe-file-operations"
SCRIPT = "safe_ops.py"
ops = load_script(SKILL, SCRIPT)


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "photos"
    (root / "sub").mkdir(parents=True)
    for rel in ("IMG_001.JPG", "IMG_002.JPG", "notes.txt", "sub/IMG_003.JPG"):
        (root / rel).write_text(rel)
    return root


def run(*args, **kw):
    return run_script(SKILL, SCRIPT, *args, **kw)


def names(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if ".safe-ops" not in p.parts)


def test_rename_dry_run_changes_nothing(tree):
    before = names(tree)
    r = run("rename", str(tree), "-r", "--match", r"^IMG_(\d+)\.JPG$", "--replace", r"photo-\1.jpg")
    assert r.returncode == 0 and "[DRY RUN]" in r.stdout and "3 change(s)" in r.stdout
    assert names(tree) == before and not (tree / ".safe-ops").exists()


def test_rename_apply_and_undo(tree):
    r = run(
        "rename", str(tree), "-r", "--match", r"^IMG_(\d+)\.JPG$", "--replace", r"photo-\1.jpg", "--apply", "--json"
    )
    data = json.loads(r.stdout)
    assert r.returncode == 0 and data["applied"] == 3
    assert names(tree) == ["notes.txt", "photo-001.jpg", "photo-002.jpg", "sub", "sub/photo-003.jpg"]
    assert (tree / "photo-001.jpg").read_text() == "IMG_001.JPG"
    log = data["undo_log"]
    dry = run("undo", log)
    assert dry.returncode == 0 and "[DRY RUN]" in dry.stdout and (tree / "photo-001.jpg").exists()
    undo = run("undo", log, "--apply", "--json")
    assert json.loads(undo.stdout)["applied"] == 3
    assert names(tree) == ["IMG_001.JPG", "IMG_002.JPG", "notes.txt", "sub", "sub/IMG_003.JPG"]


def test_rename_non_recursive(tree):
    plan = ops.plan_rename(tree.resolve(), r"^IMG_", "img_", recursive=False, include_dirs=False)
    assert len(plan["moves"]) == 2


def test_rename_conflicts_change_nothing(tree):
    (tree / "photo.jpg").write_text("existing")
    before = names(tree)
    r = run("rename", str(tree), "--match", r"^IMG_\d+\.JPG$", "--replace", "photo.jpg", "--apply", "--json")
    data = json.loads(r.stdout)
    assert r.returncode == 1 and data["applied"] == 0 and data["conflicts"]
    reasons = {c["reason"] for c in data["conflicts"]}
    assert "target exists" in reasons
    assert names(tree) == before and (tree / "photo.jpg").read_text() == "existing"


def test_rename_collision_between_sources(tree):
    plan = ops.plan_rename(tree.resolve(), r"^IMG_\d+", "same", recursive=False, include_dirs=False)
    assert any("same target as" in c["reason"] for c in plan["conflicts"])


def test_rename_invalid_name_and_bad_regex(tree):
    plan = ops.plan_rename(tree.resolve(), r"^notes\.txt$", "", recursive=False, include_dirs=False)
    assert plan["conflicts"][0]["reason"] == "invalid new name"
    r = run("rename", str(tree), "--match", "(", "--replace", "x")
    assert r.returncode == 2 and "bad --match" in r.stderr


def test_rename_directories(tree):
    plan = ops.plan_rename(tree.resolve(), "^sub$", "album", recursive=True, include_dirs=True)
    assert [Path(m["to"]).name for m in plan["moves"]] == ["album"]
    ops.apply_moves(plan["moves"])
    assert (tree / "album" / "IMG_003.JPG").exists()


def make_old(path: Path, days: float):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


def test_prune_quarantine_and_undo(tree):
    logs = tree / "logs"
    logs.mkdir()
    for name, age in (("old.log", 40), ("new.log", 1), ("old.txt", 40)):
        (logs / name).write_text(name)
        make_old(logs / name, age)
    dry = run("prune", str(tree), "-r", "--older-than", "30", "--glob", "*.log")
    assert dry.returncode == 0 and "1 file(s)" in dry.stdout and (logs / "old.log").exists()
    r = run("prune", str(tree), "-r", "--older-than", "30", "--glob", "*.log", "--apply", "--json")
    data = json.loads(r.stdout)
    assert not (logs / "old.log").exists() and (logs / "new.log").exists() and (logs / "old.txt").exists()
    moved = Path(data["quarantine"]) / "logs" / "old.log"
    assert moved.read_text() == "old.log"
    assert run("undo", data["undo_log"], "--apply").returncode == 0
    assert (logs / "old.log").read_text() == "old.log"


def test_prune_delete_needs_apply(tree):
    f = tree / "old.tmp"
    f.write_text("x")
    make_old(f, 10)
    r = run("prune", str(tree), "--older-than", "5", "--delete")
    assert r.returncode == 0 and f.exists() and "only takes effect together with --apply" in r.stderr
    r = run("prune", str(tree), "--older-than", "5", "--delete", "--apply", "--glob", "*.tmp")
    assert r.returncode == 0 and not f.exists() and "deleted permanently" in r.stdout


def test_prune_skips_symlinks(tree, tmp_path):
    target = tmp_path / "outside.txt"
    target.write_text("keep")
    make_old(target, 100)
    link = tree / "link.txt"
    link.symlink_to(target)
    plan = ops.plan_prune(tree.resolve(), 1, [], recursive=True)
    assert all(Path(p["path"]).name != "link.txt" for p in plan["files"])


def test_prune_custom_quarantine(tree, tmp_path):
    f = tree / "a.log"
    f.write_text("a")
    make_old(f, 9)
    q = tmp_path / "q"
    r = run("prune", str(tree), "--older-than", "1", "--glob", "a.log", "--quarantine", str(q), "--apply")
    assert r.returncode == 0 and (q / "a.log").exists()


def test_backup_file_and_dir(tree, tmp_path):
    dry = run("backup", str(tree / "notes.txt"), "--json")
    data = json.loads(dry.stdout)
    assert data["applied"] is False and not Path(data["backup"]).exists()
    r = json.loads(run("backup", str(tree / "notes.txt"), "--apply", "--json").stdout)
    assert Path(r["backup"]).read_text() == "notes.txt"
    r2 = json.loads(run("backup", str(tree / "notes.txt"), "--apply", "--json").stdout)
    assert r2["backup"] != r["backup"]  # never overwrites an earlier backup
    d = json.loads(run("backup", str(tree / "sub"), "--dest", str(tmp_path / "bk"), "--apply", "--json").stdout)
    assert (Path(d["backup"]) / "IMG_003.JPG").exists()
    assert run("backup", str(tree / "missing")).returncode == 2


def test_refuses_dangerous_roots(tmp_path):
    for root in ("/", os.path.expanduser("~"), "/usr", "/etc"):
        r = run("prune", root, "--older-than", "1")
        assert r.returncode == 2 and "refus" in r.stderr
    with pytest.raises(ops.Refused):
        ops.check_root(tmp_path / "missing")
    env = dict(os.environ, HOME=str(tmp_path))
    r = run("rename", str(tmp_path), "--match", "a", "--replace", "b", env=env)
    assert r.returncode == 2


def test_undo_refuses_when_blocked(tree):
    plan = ops.plan_rename(tree.resolve(), r"^notes", "memo", recursive=False, include_dirs=False)
    done = ops.apply_moves(plan["moves"])
    log = ops.write_log(tree.resolve(), "rename", done)
    (tree / "notes.txt").write_text("new file in the way")
    r = run("undo", str(log), "--apply")
    assert r.returncode == 1 and "BLOCKED" in r.stdout and (tree / "memo.txt").exists()


def test_human_sizes():
    assert ops.human(10) == "10 B" and ops.human(2048) == "2.0 KB" and ops.human(5 * 1024**3) == "5.0 GB"
