# Gates, 31 Oct 2026 (night)

Working tree on `feature/p06-learn` with the 31 Oct changes uncommitted (owner decisions applied, the Role Play supersede option, the `scenario_content link` command, the Acts extraction fixes, the device engine harness).

## Backend, run 1 (interrupted environment): not a clean gate

`backend_gate_run1_interrupted.log`, `backend_junit_run1.xml`. 3,526 passed, 10 failed, 31 errors in 52 min. It ran while the emulator, a Gradle build and page OCR shared the machine, and the WSL keepalive (Redis) lapsed mid-run.

- 31 errors: Redis unavailable (27 fixture setups got 503; 4 Redis timeouts or closed connections).
- 9 failures in `tests/video/test_video_flow.py`: ffmpeg exited with 0xC0000142 (`STATUS_DLL_INIT_FAILED`), which Windows returns when a new process cannot initialise under resource exhaustion.
- 1 real failure, fixed: `tests/unit/test_record_owner_decision.py::test_a_line_carries_the_quote_and_the_current_fingerprint` used the committed scenario ledger, which now holds the owner's approval of `scn-pm-first-weeks`, so the recorder rightly refused a second decision. The test now uses an empty temporary ledger.

## Emulator (Pixel_4 AVD, a separate installation; demo backend; the designated synthetic account)

Harnesses in `mobile/integration_test/` built as profile APKs, installed with `adb install -r`, launched with `am start`, never `flutter drive`. Logs and end screens in `emulator/`. Inputs are synthetic; AI calls used the configured Gemini free tier.

- **Scenario Engine and Role Play** (`device_engines_test.dart`, run at 22:51, fresh boot): first run **10/10 passed**, restart run **2/2 passed**, no Flutter errors.
  - Scenario list (both situations); Article 22 situation analysed (36.8 s under the gate's load; 6.6–8.0 s in quieter runs) with a citation that opened the Article 22 reader; a second tap ignored while busy.
  - Prime Minister situation: options marked "Not decided yet: more information needed" and the missing facts asked for (6.2 s).
  - Backend unreachable: "You're offline. Connect to the internet and try again."; the retry analysed the situation.
  - Role Play list (three scenarios); the Prime Minister profile; a predefined decision recorded with a citation that opened the reader; a written decision assessed in 11.8 s ("Cannot determine from available facts or verified coverage"); the Prime Minister scenario played to its summary with 15 XP from its last decision.
  - Restart (app force-stopped and relaunched): the arrest session resumed at step 1 and completed; 0 XP (already awarded). The database shows one Role Play XP event (15 XP) for the account across every completion.
- **Learn** (`device_learn_test.dart`, extended with Part V and the 11 layouts): first run **26/31 passed**, restart run **4/6 passed**, no Flutter errors. Every text the reader showed was hashed on the laptop: **18/18 identical to the approved extraction**, including three read offline from the device copy.
  - Passed: the Preamble, Part I, Articles 1, 2, 2A (omitted notice), 3, 4 and the Part V Articles 52, 53, 74–78, each with its approved explanation version; previous/next; **all 11 approved layouts rendered as structured blocks**; search by number ("4", "2A", "1"); timed search typing; bookmark added, kept after the restart and removed again (the existing bookmark untouched); reconnection; the session and the saved copy after the restart.
  - Failed (not diagnosed tonight): "offline reading" timed out waiting for a reader text block after the Preamble, Part I and Article 2A had been read offline; "save for offline reading" and "timed scrolling" timed out waiting for a widget; "part:I contents" could not scroll to a tile; the hub-tile check saw 3 of 4 tiles (the fourth is below the fold of a lazy list); "continue reading" looked for wording the Home screen no longer uses ("Continue learning").

## Backend, run 2 (the gate)

`backend_gate_run2.log`, `backend_junit_run2.xml`, 22:48–23:31, nothing else changing in the tree: `ruff format --check` clean (502 files); `ruff check` clean; `mypy` clean (497 files); pytest **3,566 passed, 0 failed, 0 errors** (22 warnings) in 43 min 19 s. The emulator ran during its first part; the suite took longer than the 28 Oct baseline (18 min) but completed clean.

## Flutter

`flutter_gate.log`, 23:07–23:11: `dart format --set-exit-if-changed lib test integration_test` clean (286 files); `flutter analyze` no issues; `flutter test` **882 passed, 0 failed** (baseline 28 Oct: 867).
