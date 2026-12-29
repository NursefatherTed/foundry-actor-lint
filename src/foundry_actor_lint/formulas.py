"""Lightweight roll-formula syntax checker for Foundry VTT dnd5e formulas."""

from __future__ import annotations

import re

_DOUBLE_OP_RE = re.compile(r"([+\-*/])\s*([+*/])|(--\s*-)")
_BAD_DICE_RE = re.compile(r"(?<![a-zA-Z0-9_])(\d*d(?![0-9@(\[]))", re.IGNORECASE)
_TRAILING_OP_RE = re.compile(r"[+\-*/]\s*$")
_LEADING_OP_RE = re.compile(r"^\s*[*/]")


def validate_formula(formula: str) -> str | None:
    """Return an error reason if a Foundry roll formula is malformed, else None."""
    text = formula.strip()
    if not text:
        return None

    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return f"Unbalanced closing parenthesis in '{text}'."
    if depth != 0:
        return f"Unbalanced opening parenthesis in '{text}'."

    if _DOUBLE_OP_RE.search(text):
        return f"Consecutive arithmetic operators in '{text}'."

    if _LEADING_OP_RE.search(text) or _TRAILING_OP_RE.search(text):
        return f"Dangling operator in '{text}'."

    if _BAD_DICE_RE.search(text):
        return f"Incomplete dice token in '{text}'."

    return None
