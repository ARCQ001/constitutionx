# Expansion checks, 1 Nov 2026 (afternoon)

The content here was published under the owner's standing authorization of 1 Nov 2026 (see `owner-decisions.md`). It is agent-prepared and source-checked; the owner did not review items personally. Emulator only; nothing here is phone evidence.

## Served on the demo (`served_counts.txt`, read-only API)

| Area | Served |
|---|---|
| Learn | 624 entries (506 Articles), 498 explanations, 11 layouts; offline pack 2.91 MB (unchanged) |
| Amendment Acts | **103 Acts** (486 sections), all fully extracted searchable text; offline pack 1.79 MB; search answers (for example "co-operative" finds Act 97's sections). Acts 15, 72 and 75 held |
| Scenario Engine | **53 cases** (2 from 31 Oct plus 51 new) |
| Role Play | **54 scenarios**, **13 roles** (11 with source-cited profiles) |
| Retrieval | 127 chunks (40 before; plus 87 for the 84 Articles the new content cites), `gemini-embedding-2`, dim 768 |

## Checks

- **Learn hierarchy** (`learn_hierarchy_check.json`): all 506 Articles sit under the Part the approved corpus assigns them, and all 34 omitted Articles are flagged as omitted in the served outline.
- **Content validation**: every new scenario, role profile and Role Play scenario passed its validator. Each quote is verbatim in the cited Article's approved text, and each page is within the Article's range; clause pages were then located in the approved PDF by their quote.
- **Role Play graphs** (`role_play_graph_check.json`, deterministic): all 54 scenarios walked over every path, 793 paths in all, each ending at the terminal node; all 400 options carry a citation. In 53 scenarios every option's consequence text is distinct.
- **Role Play through the API** (`role_play_api_paths.json`): scenarios played start to summary as check accounts, never the demo learner. The per-user limit of 60 decisions an hour (spec §9.6) was respected, not raised, so the runs were spread over time and accounts. **All 54 played to their summary**, with every recorded step cited. One session was finished from where a rate-limited attempt had left it, so its record shows 1 new decision but 3 cited steps.
- **Scenario Engine, bounded live checks** (`scenario_live_checks.json`, Gemini free tier, synthetic inputs): 8 of 8 new rule families returned rule-decided outcomes in 2.8–5.2 s. Prohibitions fired for:
  - a retroactive conviction (Article 20(1));
  - a Money Bill introduced in the Council of States (109);
  - an emergency without the Cabinet's written decision (352(3));
  - refusing schooling (21A);
  - dismissal by a subordinate authority (311).

  Undecided options asked clarifying questions. The model extracts facts; the rules decide.
- **Emulator** (`emulator/`, final harness run). First run: 11 of 13 flows passed. Restart run: 2 of 2 passed. No Flutter errors.
  - Article 22 analysis; its citation opened Article 22.
  - The new Money Bill family: "Prohibited", and its citation opened Article 109.
  - PM missing facts.
  - Offline error and retry.
  - Role profiles.
  - A predefined decision, whose citation opened Article 22.
  - The PM, President (new role) and Sarpanch (new role) scenarios played to their summaries.
  - Resume after restart.
  - XP awarded once only: 0 on replays, after 15 XP on each first completion in an earlier run.
  - **Failed (harness, not app):** the two library-list flows time out on the first visit waiting for the "N available" label, although the library is open. A manual first visit on the normal APK shows "53 available" (`screens/scenario_library.png`). Also, `role_play_written` timed out once in this run after passing in the three runs before it.

## Gates (one run on `f2dc39c`, nothing else running)

- **Backend:** `ruff format` clean (506 files); `mypy` clean (501 files); pytest **3,581 passed, 0 failed** (21 min 37 s).
  - `ruff check` found 2 import-order errors in two test files (left by a rename); both were fixed with `ruff check --fix`.
  - After the fix, the whole tree lints clean and those two test files pass (14 tests).
- **Flutter:** format clean (289 files), analyze clean, **889 tests passed**.
