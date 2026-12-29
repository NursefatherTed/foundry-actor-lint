"""Unit tests for FAL001-FAL006 rules and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from foundry_actor_lint.cli import main
from foundry_actor_lint.rules import fix_duplicate_ids, lint_document, lint_file


def _valid_v4_npc() -> dict:
    return {
        "name": "Clearinghouse Bailiff",
        "type": "npc",
        "img": "icons/svg/mystery-man.svg",
        "prototypeToken": {"texture": {"src": "worlds/pneumatic/tokens/bailiff.webp"}},
        "system": {"details": {"cr": 9}},
        "items": [
            {
                "_id": "a1b2c3d4e5f6g7h8",
                "name": "Receipt-Cane",
                "type": "weapon",
                "img": "icons/weapons/staves/staff-ornate-gold.webp",
                "system": {
                    "activities": {
                        "act01": {
                            "type": "attack",
                            "damage": {"parts": [{"custom": {"formula": "2d8 + @mod"}}]},
                        },
                        "act02": {
                            "type": "save",
                            "save": {"ability": ["con"], "dc": {"formula": "16"}},
                        },
                    }
                },
            }
        ],
    }


def _valid_v3_npc() -> dict:
    return {
        "name": "Legacy Guard",
        "type": "npc",
        "img": "icons/svg/mystery-man.svg",
        "system": {"details": {"cr": 2}},
        "items": [
            {
                "_id": "1111222233334444",
                "name": "Spear",
                "type": "weapon",
                "system": {"damage": {"parts": [["1d6 + @mod", "piercing"]]}},
            }
        ],
    }


def test_valid_v4_and_v3_pass_cleanly() -> None:
    r4 = lint_document(_valid_v4_npc())
    assert r4.schema_version == "dnd5e-v4"
    assert r4.findings == []
    assert r4.passed(strict=True)

    r3 = lint_document(_valid_v3_npc())
    assert r3.schema_version == "dnd5e-v3"
    assert r3.findings == []
    assert r3.passed(strict=True)


def test_fal001_legacy_data_root() -> None:
    doc = {"name": "Old Monster", "type": "npc", "data": {"details": {"cr": 1}}}
    report = lint_document(doc)
    assert any(f.code == "FAL001" for f in report.findings)
    assert not report.passed()


def test_fal001_mixed_v3_and_v4_schema() -> None:
    doc = _valid_v4_npc()
    doc["items"].append(
        {
            "_id": "z9y8x7w6v5u4t3s2",
            "name": "Old Dagger",
            "type": "weapon",
            "system": {"damage": {"parts": [["1d4 + @mod", "piercing"]]}},
        }
    )
    report = lint_document(doc)
    assert any(f.code == "FAL001" for f in report.findings)


def test_fal002_broken_formulas() -> None:
    doc = _valid_v4_npc()
    doc["items"][0]["system"]["activities"]["act01"]["damage"]["parts"][0]["custom"]["formula"] = "(2d8 + + 5"
    report = lint_document(doc)
    assert any(f.code == "FAL002" for f in report.findings)


def test_fal003_local_windows_path_leak() -> None:
    doc = _valid_v4_npc()
    doc["prototypeToken"]["texture"]["src"] = r"C:\Users\Lenovo\Pictures\bailiff.png"
    report = lint_document(doc)
    assert any(f.code == "FAL003" for f in report.findings)
    assert report.passed(strict=False)
    assert not report.passed(strict=True)


def test_fal004_cr_npc_without_items_and_zero_dc() -> None:
    empty_npc = {"name": "Empty Boss", "type": "npc", "system": {"details": {"cr": 5}}, "items": []}
    assert any(f.code == "FAL004" for f in lint_document(empty_npc).findings)

    bad_save = _valid_v4_npc()
    bad_save["items"][0]["system"]["activities"]["act02"]["save"]["dc"]["formula"] = "0"
    assert any(f.code == "FAL004" for f in lint_document(bad_save).findings)


def test_fal005_duplicate_ids_and_safe_fix() -> None:
    doc = _valid_v4_npc()
    doc["items"].append(dict(doc["items"][0], name="Duplicate Cane"))
    report = lint_document(doc)
    assert any(f.code == "FAL005" for f in report.findings)

    fixed, count = fix_duplicate_ids(doc)
    assert count == 1
    assert fixed["items"][0]["_id"] != fixed["items"][1]["_id"]
    assert lint_document(fixed).passed(strict=True)


def test_fal006_bom_and_invalid_json(tmp_path: Path) -> None:
    bom_file = tmp_path / "bom.json"
    bom_file.write_bytes(b"\xef\xbb\xbf" + json.dumps(_valid_v4_npc()).encode("utf-8"))
    report, _ = lint_file(bom_file)
    assert any(f.code == "FAL006" for f in report.findings)

    bad_json = tmp_path / "trailing_comma.json"
    bad_json.write_text('{"name": "Oops",}', encoding="utf-8")
    bad_report, parsed = lint_file(bad_json)
    assert parsed is None
    assert any(f.code == "FAL006" for f in bad_report.findings)


def test_cli_fix_ids_writes_copy_and_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = _valid_v4_npc()
    doc["items"].append(dict(doc["items"][0], name="Duplicate Cane"))
    src_file = tmp_path / "boss.json"
    src_file.write_text(json.dumps(doc), encoding="utf-8")

    rc = main([str(src_file), "--fix-ids", "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    fixed_path = Path(payload["fixed_file"])
    assert fixed_path.name == "boss.fixed.json"
    assert fixed_path.is_file()

    # Original stays untouched; fixed copy passes cleanly
    assert main([str(fixed_path)]) == 0
    assert main([str(tmp_path / "missing.json")]) == 2
