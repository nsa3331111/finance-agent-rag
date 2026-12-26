"""The audit log is append-only in effect: any edit, deletion or reordering is caught by verify."""

import json

import app.agent as agent
from app import audit


def _log_three(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG", str(path))
    for q in ["Why is rent up this month?", "When must a variance go to the CFO?", "Why is rent up this month?"]:
        agent.ask(q)
    agent.ask("Why is rent up this month?", tamper_answer=True)
    return path


def test_every_answer_is_logged_and_chain_verifies(tmp_path, monkeypatch):
    path = _log_three(tmp_path, monkeypatch)
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["seq"] for r in lines] == [1, 2, 3, 4]
    assert lines[0]["prev"] == audit.GENESIS and lines[1]["prev"] == lines[0]["hash"]
    assert lines[0]["status"] == "verified" and lines[3]["status"] == "held"
    assert lines[3]["failed_checks"] == ["figures_match_ledger"]
    ok, msg = audit.verify_file(path)
    assert ok, msg


def test_editing_an_answer_is_detected(tmp_path, monkeypatch):
    path = _log_three(tmp_path, monkeypatch)
    lines = path.read_text().splitlines()
    record = json.loads(lines[1])
    record["answer"] = record["answer"].replace("500,000", "900,000")
    lines[1] = json.dumps(record, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")
    ok, msg = audit.verify_file(path)
    assert not ok and "line 2 was changed" in msg


def test_rehashing_an_edited_line_still_breaks_the_next_one(tmp_path, monkeypatch):
    path = _log_three(tmp_path, monkeypatch)
    lines = path.read_text().splitlines()
    record = json.loads(lines[1])
    record["status"] = "verified"
    record["answer"] = "Edited."
    record["hash"] = audit._digest(record)
    lines[1] = json.dumps(record, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")
    ok, msg = audit.verify_file(path)
    assert not ok and "line 3 does not follow line 2" in msg


def test_deleting_a_line_is_detected(tmp_path, monkeypatch):
    path = _log_three(tmp_path, monkeypatch)
    lines = path.read_text().splitlines()
    del lines[1]
    path.write_text("\n".join(lines) + "\n")
    ok, msg = audit.verify_file(path)
    assert not ok and "line 2" in msg


def test_cli_exit_codes(tmp_path, monkeypatch, capsys):
    path = _log_three(tmp_path, monkeypatch)
    assert audit.main(["verify", str(path)]) == 0
    path.write_text(path.read_text().replace("CFO", "CEO", 1))
    assert audit.main(["verify", str(path)]) == 1
    assert "BROKEN" in capsys.readouterr().out
