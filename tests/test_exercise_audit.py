"""Refuse drift even if final chips or the number of exercises still agree."""
import json
import subprocess

from pokerkit import HandHistory
import pytest

from scripts import audit_exercises as check, package


def bank():
    return json.loads((check.WEB/"pots.json").read_text(encoding="utf8"))


def test_verify_all_exercises():
    check.audit()


def test_export_with_same_payout_and_different_cards():
    item = next(h for h in bank()["items"] if h["move"] == "fold")
    # Reverse two hole cards in the export. The final stack check still passes.
    a,b = item["hole"]
    changed = item["phh"].replace(a+b, b+a)
    assert changed != item["phh"]
    assert list(HandHistory.loads(changed))[-1].stacks == list(HandHistory.loads(item["phh"]))[-1].stacks
    with pytest.raises(ValueError, match="differs from replay"):
        check.verify_item(dict(item, phh=changed), betting=False)


def test_wrong_unplayed_return_and_hand_name():
    item = bank()["items"][0]
    other = "call" if item["move"] == "fold" else "fold"
    outcomes = {**item["outcomes"], other: 0}
    for change in (dict(outcomes=outcomes), dict(theirs="Wrong rank"), dict(extra="personal note")):
        with pytest.raises(ValueError, match="differs from replay"):
            check.verify_item(dict(item, **change), betting=False)


def test_refuse_colliding_exports():
    data = bank()
    data["items"][1] = data["items"][0]
    with pytest.raises(ValueError, match="Duplicate exercise"):
        check.verify_bank(data, betting=False)


def test_packaging_stops_before_build_on_audit_failure(tmp_path, monkeypatch):
    calls = []
    def reject(args, **kwargs):
        calls.append(args)
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(package, "ROOT", tmp_path)
    monkeypatch.setattr(package, "DATA", [])
    monkeypatch.setattr(package.subprocess, "run", reject)
    with pytest.raises(subprocess.CalledProcessError):
        package.build("audit-test")
    assert len(calls) == 1 and calls[0][1:] == ["-m", "scripts.audit_exercises"]
    assert not (tmp_path/"dist").exists()
