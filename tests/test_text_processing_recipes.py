import json
import shutil
import subprocess

import pytest

from conftest import FIXTURES, load_script, run_script

SKILL = "text-processing-recipes"
SCRIPT = "field_preview.py"
fp = load_script(SKILL, SCRIPT)
TEXT = FIXTURES / "text"


def detect(name: str) -> dict:
    return fp.detect((TEXT / name).read_bytes())


def test_csv_with_quotes_and_crlf():
    res = detect("sales.csv")
    assert res["format"] == "csv" and res["delimiter"] == "comma" and res["header"] is True
    assert res["line_endings"] == "CRLF"
    assert [f["name"] for f in res["fields"]] == ["id", "name", "city", "amount"]
    assert res["fields"][1]["sample"] == "Smith, Jane"
    joined = " ".join(res["warnings"])
    assert "CRLF" in joined and "quoted fields contain the comma" in joined
    assert res["suggestions"][0].startswith("tr -d")
    assert any("csv.reader" in s for s in res["suggestions"])


def test_tsv():
    res = detect("users.tsv")
    assert res["format"] == "tsv" and res["warnings"] == []
    assert res["fields"][2] == {"index": 3, "name": "shell", "sample": "/bin/bash"}
    assert "awk -F'\\t' '{print $3}' FILE        # field 3 (shell)" in res["suggestions"]
    assert "cut -f3 FILE" in res["suggestions"]


def test_access_log_is_whitespace_not_colon():
    res = detect("access.log")
    assert res["format"] == "columns" and res["delimiter"] == "whitespace"
    assert res["fields"][0]["sample"] == "203.0.113.5" and len(res["fields"]) == 10
    assert res["header"] is False


def test_jsonl_and_json():
    res = detect("events.jsonl")
    assert res["format"] == "jsonl"
    assert [f["name"] for f in res["fields"]] == ["ts", "level", "msg", "code"]
    assert "jq -r '.ts' FILE" in res["suggestions"]
    doc = fp.detect(b'[{"a": 1, "b": 2}]')
    assert doc["format"] == "json" and doc["suggestions"][0] == "jq -r '.[] | .a' FILE"
    obj = fp.detect(b'{"name": "x", "items": []}\n')
    assert obj["format"] == "json" and [f["name"] for f in obj["fields"]] == ["name", "items"]


def test_ragged_semicolon_file():
    res = detect("ragged.txt")
    assert res["delimiter"] == "semicolon"
    assert any("ragged rows" in w for w in res["warnings"])


@pytest.mark.parametrize(
    "data,needle",
    [
        (b"\xef\xbb\xbfa,b\n1,2\n", "BOM"),
        (b"a,b\n1,2", "no newline at end"),
        (b"a,b\r\n1,2\n", "mixed line endings"),
        (b"name\ncaf\xe9\n", "not valid UTF-8"),
        ("a,b\n1,2\n".encode("utf-16"), "UTF-16"),
    ],
)
def test_warnings(data, needle):
    assert any(needle in w for w in fp.detect(data)["warnings"])


def test_empty_input():
    assert fp.detect(b"")["format"] == "empty"


def test_passwd_style_colon_file():
    res = fp.detect(b"root:x:0:0:root:/root:/bin/bash\nbob:x:1000:1000:Bob:/home/bob:/bin/zsh\n")
    assert res["delimiter"] == "colon" and len(res["fields"]) == 7


def test_cli(tmp_path):
    r = run_script(SKILL, SCRIPT, str(TEXT / "users.tsv"))
    assert r.returncode == 0 and "format: tsv" in r.stdout and "$3" in r.stdout
    strict = run_script(SKILL, SCRIPT, str(TEXT / "sales.csv"), "--strict")
    assert strict.returncode == 1 and "WARNING" in strict.stdout
    js = run_script(SKILL, SCRIPT, "-", "--json", stdin="x y z\n1 2 3\n")
    assert json.loads(js.stdout)["delimiter"] == "whitespace"
    assert run_script(SKILL, SCRIPT, str(tmp_path / "missing")).returncode == 2


@pytest.mark.skipif(not shutil.which("awk"), reason="awk not installed")
def test_suggested_awk_command_works():
    res = detect("users.tsv")
    cmd = res["suggestions"][0].split("#")[0].strip().replace("FILE", str(TEXT / "users.tsv"))
    out = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, check=True).stdout
    assert out.splitlines() == ["shell", "/bin/bash", "/bin/zsh"]


def test_python_csv_suggestion_handles_quotes():
    res = detect("sales.csv")
    cmd = next(s for s in res["suggestions"] if "csv.reader" in s).split("   #")[0]
    cmd = cmd.replace("python3", "python3 -I").replace("< FILE", f"< '{TEXT / 'sales.csv'}'")
    out = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, check=True).stdout
    assert out.splitlines() == ["city", "Dhaka", "Chattogram", "Sylhet"]
