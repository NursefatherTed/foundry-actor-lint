"""Command-line interface for foundry-actor-lint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .rules import LintReport, fix_duplicate_ids, lint_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="foundry-actor-lint",
        description="Validate Foundry VTT dnd5e Actor/Item JSON exports (FAL001-FAL006).",
    )
    parser.add_argument("json_path", type=Path, help="Path to exported Foundry JSON file.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Treat WARNING findings as failures.")
    parser.add_argument(
        "--fix-ids",
        action="store_true",
        help="Write a copy (<stem>.fixed.json) with colliding _id values regenerated.",
    )
    return parser


def format_text_report(report: LintReport, strict: bool = False) -> str:
    status = "PASS" if report.passed(strict=strict) else "FAIL"
    lines = [f"[{status}] {report.source} (schema={report.schema_version})"]
    if not report.findings:
        lines.append("  Checks: FAL001-FAL006 all passed cleanly.")
    else:
        for finding in report.findings:
            lines.append(
                f"  [{finding.severity}] {finding.code} ({finding.name}) @ {finding.path}: {finding.message}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    json_path: Path = args.json_path
    if not json_path.is_file():
        print(f"Error: File not found: {json_path}", file=sys.stderr)
        return 2

    report, parsed = lint_file(json_path)

    fixed_output: Path | None = None
    if args.fix_ids and parsed is not None:
        cleaned, fixed_count = fix_duplicate_ids(parsed)
        if fixed_count > 0:
            fixed_output = json_path.with_name(f"{json_path.stem}.fixed.json")
            fixed_output.write_text(json.dumps(cleaned, indent=2) + "\n", encoding="utf-8")

    if args.as_json:
        payload = report.to_dict()
        if fixed_output is not None:
            payload["fixed_file"] = str(fixed_output)
        print(json.dumps(payload, indent=2))
    else:
        print(format_text_report(report, strict=args.strict))
        if fixed_output is not None:
            print(f"  [FIXED] Wrote deduplicated copy to: {fixed_output}")

    return 0 if report.passed(strict=args.strict) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
