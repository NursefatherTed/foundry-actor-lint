"""Zero-dependency validator for Foundry VTT dnd5e Actor and Item JSON exports."""

from .rules import Finding, LintReport, fix_duplicate_ids, lint_document, lint_file

__all__ = ["Finding", "LintReport", "fix_duplicate_ids", "lint_document", "lint_file"]
__version__ = "0.1.0"
