# `foundry-actor-lint`

Zero-dependency Python CLI validator & safe ID sanitizer for Foundry VTT `dnd5e` (v3 & v4) Actor and Item JSON exports (`FAL001`–`FAL006`).

## Usage

```bash
python -m foundry_actor_lint.cli actor.json
python -m foundry_actor_lint.cli actor.json --json --strict
python -m foundry_actor_lint.cli actor.json --fix-ids
```

## Exit Codes

- `0`: Pass (no `ERROR` findings; and no `WARNING` findings when `--strict` is set)
- `1`: Validation failed
- `2`: CLI usage error or unreadable file

## Rules

| Code | Severity | Check | Description |
| :--- | :--- | :--- | :--- |
| `FAL001` | `ERROR` | Schema & Version Drift | Missing `name`/`type`/`system` roots, legacy `data.*` root keys, or mixed v3/v4 damage structures. |
| `FAL002` | `ERROR` | Roll Formula Sanity | Unbalanced parens, double operators (`+ +`, `--`), or malformed dice terms across v3 & v4 activities. |
| `FAL003` | `WARNING` | Asset & Token Path Hygiene | Flags local absolute paths (`C:\...`, `/Users/...`, `file:///...`) or Windows backslashes while allowlisting Foundry virtual prefixes (`icons/`, `systems/`, `modules/`, `worlds/`, `https://`). |
| `FAL004` | `WARNING` | Action & Save Completeness | Flags NPCs with `cr > 0` and zero action items, or save activities missing `ability` or with `dc == 0`. |
| `FAL005` | `ERROR` | Duplicate `_id` Collision | Detects duplicate `_id` strings in `items[]` or `effects[]` (fixable safely via `--fix-ids` to `<stem>.fixed.json`). |
| `FAL006` | `ERROR` | Strict UTF-8 & JSON Syntax | Catches UTF-8 BOMs, trailing commas, or invalid JSON before Foundry rejects the import. |
