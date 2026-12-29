"""Core FAL001-FAL006 lint rules and safe _id deduplicator."""

from __future__ import annotations

import copy
import json
import re
import secrets
import string
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .formulas import validate_formula

_ALPHANUM = string.ascii_letters + string.digits
_LOCAL_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|file:///|/Users/|/home/|\\\\)", re.IGNORECASE)
_ALLOWED_VIRTUAL_PREFIXES = ("icons/", "systems/", "modules/", "worlds/", "https://", "http://")


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # "ERROR" | "WARNING"
    name: str
    message: str
    path: str = "$"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LintReport:
    source: str
    schema_version: str = "unknown"
    findings: list[Finding] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "WARNING")

    def passed(self, strict: bool = False) -> bool:
        if self.error_count > 0:
            return False
        if strict and self.warning_count > 0:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "schema_version": self.schema_version,
            "errors": self.error_count,
            "warnings": self.warning_count,
            "findings": [f.to_dict() for f in self.findings],
        }


def _detect_schema(doc: dict[str, Any]) -> tuple[str, list[Finding]]:
    findings: list[Finding] = []
    has_data = "data" in doc and isinstance(doc.get("data"), dict)
    has_system = "system" in doc and isinstance(doc.get("system"), dict)

    if not isinstance(doc.get("name"), str) or not doc["name"].strip():
        findings.append(Finding("FAL001", "ERROR", "Schema & Version Drift", "Missing or empty top-level 'name'.", "$.name"))
    if not isinstance(doc.get("type"), str) or not doc["type"].strip():
        findings.append(Finding("FAL001", "ERROR", "Schema & Version Drift", "Missing or empty top-level 'type'.", "$.type"))

    if has_data and not has_system:
        findings.append(
            Finding(
                "FAL001",
                "ERROR",
                "Schema & Version Drift",
                "Legacy root 'data' object detected without modern 'system' root.",
                "$.data",
            )
        )
        return "legacy-v2", findings

    if not has_system:
        findings.append(
            Finding(
                "FAL001",
                "ERROR",
                "Schema & Version Drift",
                "Missing required top-level 'system' object.",
                "$.system",
            )
        )
        return "invalid", findings

    saw_v3 = False
    saw_v4 = False
    items = doc.get("items")
    check_targets = items if isinstance(items, list) else [doc]
    for item in check_targets:
        if not isinstance(item, dict):
            continue
        sys_obj = item.get("system")
        if not isinstance(sys_obj, dict):
            continue
        if isinstance(sys_obj.get("activities"), dict) and sys_obj["activities"]:
            saw_v4 = True
        dmg = sys_obj.get("damage")
        if isinstance(dmg, dict) and isinstance(dmg.get("parts"), list) and dmg["parts"]:
            saw_v3 = True

    if saw_v3 and saw_v4:
        findings.append(
            Finding(
                "FAL001",
                "ERROR",
                "Schema & Version Drift",
                "Mixed dnd5e v3 (system.damage.parts) and v4 (system.activities) item schemas detected.",
                "$.items",
            )
        )
        return "mixed-v3-v4", findings
    if saw_v4:
        return "dnd5e-v4", findings
    if saw_v3:
        return "dnd5e-v3", findings
    return "dnd5e-generic", findings


def _check_formulas(doc: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    targets: list[tuple[str, dict[str, Any]]] = []
    if isinstance(doc.get("items"), list):
        for idx, item in enumerate(doc["items"]):
            if isinstance(item, dict):
                targets.append((f"$.items[{idx}]", item))
    else:
        targets.append(("$", doc))

    for base_path, item in targets:
        sys_obj = item.get("system")
        if not isinstance(sys_obj, dict):
            continue

        # v3 damage.parts: [[formula, type], ...]
        dmg = sys_obj.get("damage")
        if isinstance(dmg, dict) and isinstance(dmg.get("parts"), list):
            for p_idx, part in enumerate(dmg["parts"]):
                if isinstance(part, list) and part and isinstance(part[0], str):
                    err = validate_formula(part[0])
                    if err:
                        findings.append(Finding("FAL002", "ERROR", "Roll Formula Sanity", err, f"{base_path}.system.damage.parts[{p_idx}]"))

        # v4 activities
        activities = sys_obj.get("activities")
        if isinstance(activities, dict):
            for act_id, act in activities.items():
                if not isinstance(act, dict):
                    continue
                act_dmg = act.get("damage")
                if isinstance(act_dmg, dict) and isinstance(act_dmg.get("parts"), list):
                    for p_idx, part in enumerate(act_dmg["parts"]):
                        if isinstance(part, dict):
                            for key in ("custom", "formula", "bonus"):
                                val = part.get(key)
                                if isinstance(val, dict):
                                    val = val.get("formula")
                                if isinstance(val, str):
                                    err = validate_formula(val)
                                    if err:
                                        findings.append(
                                            Finding(
                                                "FAL002",
                                                "ERROR",
                                                "Roll Formula Sanity",
                                                err,
                                                f"{base_path}.system.activities.{act_id}.damage.parts[{p_idx}].{key}",
                                            )
                                        )
                save_obj = act.get("save")
                if isinstance(save_obj, dict) and isinstance(save_obj.get("dc"), dict):
                    dc_formula = save_obj["dc"].get("formula")
                    if isinstance(dc_formula, str):
                        err = validate_formula(dc_formula)
                        if err:
                            findings.append(
                                Finding(
                                    "FAL002",
                                    "ERROR",
                                    "Roll Formula Sanity",
                                    err,
                                    f"{base_path}.system.activities.{act_id}.save.dc.formula",
                                )
                            )
    return findings


def _check_asset_paths(doc: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    candidates: list[tuple[str, Any]] = [("$.img", doc.get("img"))]
    proto = doc.get("prototypeToken")
    if isinstance(proto, dict) and isinstance(proto.get("texture"), dict):
        candidates.append(("$.prototypeToken.texture.src", proto["texture"].get("src")))
    if isinstance(doc.get("items"), list):
        for idx, item in enumerate(doc["items"]):
            if isinstance(item, dict):
                candidates.append((f"$.items[{idx}].img", item.get("img")))

    for path, val in candidates:
        if not isinstance(val, str) or not val.strip():
            continue
        raw = val.strip()
        if _LOCAL_PATH_RE.match(raw) or "\\" in raw:
            findings.append(
                Finding(
                    "FAL003",
                    "WARNING",
                    "Asset & Token Path Hygiene",
                    f"Local or Windows-backslash asset path '{raw}' will break on Foundry import.",
                    path,
                )
            )
            continue
        if raw.startswith(_ALLOWED_VIRTUAL_PREFIXES):
            continue
    return findings


def _check_action_and_save_completeness(doc: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    if doc.get("type") == "npc":
        sys_obj = doc.get("system") if isinstance(doc.get("system"), dict) else {}
        details = sys_obj.get("details") if isinstance(sys_obj.get("details"), dict) else {}
        cr = details.get("cr", 0)
        try:
            cr_val = float(cr)
        except (TypeError, ValueError):
            cr_val = 0.0

        items = doc.get("items") if isinstance(doc.get("items"), list) else []
        if cr_val > 0 and len(items) == 0:
            findings.append(
                Finding(
                    "FAL004",
                    "WARNING",
                    "Action & Save Completeness",
                    f"NPC has CR {cr_val:g} but zero items/actions.",
                    "$.items",
                )
            )

    items_list = doc.get("items") if isinstance(doc.get("items"), list) else [doc]
    for idx, item in enumerate(items_list):
        if not isinstance(item, dict):
            continue
        sys_obj = item.get("system")
        if not isinstance(sys_obj, dict):
            continue
        activities = sys_obj.get("activities")
        if isinstance(activities, dict):
            for act_id, act in activities.items():
                if not isinstance(act, dict) or act.get("type") != "save":
                    continue
                save_obj = act.get("save") if isinstance(act.get("save"), dict) else {}
                ability = save_obj.get("ability")
                has_ability = bool(ability) if isinstance(ability, (str, list)) else False
                dc_obj = save_obj.get("dc") if isinstance(save_obj.get("dc"), dict) else {}
                dc_formula = str(dc_obj.get("formula", "")).strip()
                if not has_ability or dc_formula == "0":
                    findings.append(
                        Finding(
                            "FAL004",
                            "WARNING",
                            "Action & Save Completeness",
                            f"Save activity '{act_id}' is missing target ability or has dc == 0.",
                            f"$.items[{idx}].system.activities.{act_id}",
                        )
                    )
    return findings


def _check_duplicate_ids(doc: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    for collection in ("items", "effects"):
        entries = doc.get(collection)
        if not isinstance(entries, list):
            continue
        seen: dict[str, int] = {}
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            eid = entry.get("_id")
            if not isinstance(eid, str) or not eid:
                continue
            if eid in seen:
                findings.append(
                    Finding(
                        "FAL005",
                        "ERROR",
                        "Duplicate _id Collision",
                        f"Duplicate _id '{eid}' in {collection} (first seen at index {seen[eid]}).",
                        f"$.{collection}[{idx}]._id",
                    )
                )
            else:
                seen[eid] = idx
    return findings


def fix_duplicate_ids(doc: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Return a deep copy with colliding _id values replaced by fresh 16-char alphanumeric IDs."""
    cloned = copy.deepcopy(doc)
    fixed_count = 0
    for collection in ("items", "effects"):
        entries = cloned.get(collection)
        if not isinstance(entries, list):
            continue
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            eid = entry.get("_id")
            if not isinstance(eid, str) or not eid:
                continue
            if eid in seen:
                new_id = "".join(secrets.choice(_ALPHANUM) for _ in range(16))
                while new_id in seen:
                    new_id = "".join(secrets.choice(_ALPHANUM) for _ in range(16))
                entry["_id"] = new_id
                seen.add(new_id)
                fixed_count += 1
            else:
                seen.add(eid)
    return cloned, fixed_count


def lint_document(doc: dict[str, Any], source: str = "<in-memory>") -> LintReport:
    """Run FAL001-FAL005 on a parsed Foundry JSON dictionary."""
    schema_version, findings = _detect_schema(doc)
    findings.extend(_check_formulas(doc))
    findings.extend(_check_asset_paths(doc))
    findings.extend(_check_action_and_save_completeness(doc))
    findings.extend(_check_duplicate_ids(doc))
    return LintReport(source=source, schema_version=schema_version, findings=findings)


def lint_file(path: Path) -> tuple[LintReport, dict[str, Any] | None]:
    """Read raw bytes, run FAL006 strict UTF-8/JSON checks, then FAL001-FAL005."""
    raw_bytes = path.read_bytes()
    findings: list[Finding] = []

    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        findings.append(
            Finding(
                "FAL006",
                "ERROR",
                "Strict UTF-8 & JSON Syntax",
                "File starts with a UTF-8 BOM (EF BB BF); save as plain UTF-8 without BOM.",
                "$",
            )
        )
        raw_text = raw_bytes.decode("utf-8-sig", errors="replace")
    else:
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            findings.append(
                Finding(
                    "FAL006",
                    "ERROR",
                    "Strict UTF-8 & JSON Syntax",
                    f"Invalid UTF-8 encoding: {exc}",
                    "$",
                )
            )
            return LintReport(source=str(path), schema_version="invalid", findings=findings), None

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        findings.append(
            Finding(
                "FAL006",
                "ERROR",
                "Strict UTF-8 & JSON Syntax",
                f"JSON syntax error at line {exc.lineno}, col {exc.colno}: {exc.msg}",
                "$",
            )
        )
        return LintReport(source=str(path), schema_version="invalid", findings=findings), None

    if not isinstance(parsed, dict):
        findings.append(
            Finding(
                "FAL006",
                "ERROR",
                "Strict UTF-8 & JSON Syntax",
                "Top-level JSON value must be an object.",
                "$",
            )
        )
        return LintReport(source=str(path), schema_version="invalid", findings=findings), None

    report = lint_document(parsed, source=str(path))
    report.findings = findings + report.findings
    return report, parsed
