# Gate baseline, 28 Oct 2026 (evening)

One complete run of each gate on the final candidate, before any content approval.

| Gate | Result | Files |
|---|---|---|
| Backend | ruff and format clean; mypy clean (484 files); pytest **3,504 passed, 0 failed, 0 skipped** in 1,105.9 s | `backend_gate.log`, `backend_junit.xml`, `backend_test_ids.txt` (3,504 ids) |
| Flutter | `dart format` and `flutter analyze` clean; **867 tests passed** | `flutter_gate.log`, `flutter_test_names.txt` (867 names) |

Commands: `python -m pytest -p no:cacheprovider -rfE --junitxml=…` from `backend/`; `dart format --output=none --set-exit-if-changed lib test`, `flutter analyze` and `flutter test` from `mobile/`. Test ids were collected with `pytest --collect-only -q -o addopts="--strict-markers --strict-config"`. The pyproject's own `-q` hides ids.

## Unresolved historical discrepancy

- 3,474 passed at 00:44 on 28 Oct (a complete run with a totals line).
- A later whole-suite run on 28 Oct executed 3,449 tests (3,448 passed, 1 failed). It was counted from progress characters, because no totals line was written.
- 3,496 tests existed before the 8 added on the evening of 28 Oct.

The 47-test difference between that run and this baseline is **unresolved**. The earlier logs were written in quiet mode with no per-file counts, so they cannot be reconciled. This baseline replaces them for future comparisons.
