# Physical-device test — 19 October 2026

Phone: model 2201117PI (HyperOS), USB, `adb reverse tcp:8000` (API) and `tcp:8002` (local media
server). Signing certificate unchanged (`e73d5afe…`); every build installed with `adb install -r`;
first-install time unchanged (2026-10-17 10:13:57), so app data was preserved. Account: the
designated synthetic account, already signed in. Backend: local demo (`constitutionx_demo` at
revision 0011), AI Teacher/documents/scenario switches on in the local dev configuration only,
local Chroma, Gemini free tier, local storage + local media server (not hosted storage or CDN).

Flows were driven by integration tests built into profile APKs (`integration_test/
device_flows_test.dart`, `integration_test/device_documents_test.dart`) because HyperOS blocks
`adb shell input`; results were read from logcat (`CX_REPORT`, `CX_STEP`). The one manual step was
choosing a file in the Android system file picker. The normal app was reinstalled afterwards.

## Results (observed on the phone)

| Flow | Phone result | Backend evidence |
|---|---|---|
| AI Teacher question → grounded answer → citation | Passed: "cited Article 21 after 7,406 ms" | `POST /ai-teacher/messages 201`; server 4.9 s (generation 2.2 s, query embedding 0.7 s, vector search 1.9 s cold, other 0.2 s) |
| Saved conversation → reopen | Passed: reopened with its citation in 125 ms | `GET /ai-teacher/threads 200`, `GET /ai-teacher/threads/{id} 200` |
| Scanned PDF via system picker → OCR → ready | Passed: Ready 3.2 s after upload | `POST /documents 202`; worker `document_processed ready` 2.1 s; page read by local OCR |
| Question on the scanned notes → cited answer | Passed: cited "cx-synthetic-scanned-notes.pdf · p. 1" after 5,177 ms | `POST /messages 201`; server 5.0 s (generation 2.1 s, embedding 2.5 s) |
| Delete document → saved answer marks source | Passed: deleted; reopened answer shows "no longer available" (2 elements) | `DELETE /documents/{id} 204`; `GET /threads/{id} 200` |
| Refusal state (off-topic question) | Passed: refusal shown after 1,557 ms | `POST /messages 422` |
| Video play → seek → pause → leave → resume | Passed: started in 3,974 ms; seeked to ~80 %; reopened with Resume offered | `POST /playback 200`; `PUT /progress 200` ×6 |
| App restart → resume | Passed: fresh process offered "You stopped at 0:34" | position 34 s stored |
| Signed link expiry during a session → refresh | Passed: link lifetime 60 s for this run; after 70 s paused, seek to start → playing again 5.0–5.3 s later | media server 403 on the expired link, then a second `POST /playback 200` |
| Captions + transcript | Passed: caption overlay "Synthetic caption one…" after 110 ms; toggle off hid it; tapping the 0:18 transcript line moved playback to 18 s | `GET /transcript 200`, `GET /captions 200` |

## Incidents
- **Wrong file (incident).** A document that was not the synthetic fixture (17 pages) was chosen
  in the picker and processed. Its extracted text was sent to Gemini's embedding API on the free
  tier before this was noticed. **Receipt by the provider cannot be undone.** Locally, on the
  owner's instruction, it was deleted through the app's deletion path; afterwards 0 document,
  page and chunk rows and 0 Chroma vectors remained, staged bytes had already been discarded,
  and OCR page images are deleted after every run. No question or generation used it. None of
  its contents were copied into any report or log (logs record outcomes and counts only).
  Prevention, added the same day: a development-only fixture allowlist
  (`DOCUMENT_TEST_ALLOWLIST`, SHA-256 of each synthetic fixture) refuses any other upload before
  it is stored, so it never reaches extraction, OCR or Gemini (a filename proves nothing); and
  the app now asks for confirmation before any upload, showing the file name, size, that it came
  from the phone, and that its extracted text will be sent to Gemini (the filename is not).
- The first synthetic scanned PDF was built wrongly (image placed mostly off the page) and ended
  `failed` with "No readable text was found" — the honest outcome; the file was rebuilt.
- The main answer model (`gemini-3.8-flash`) timed out twice (504 at 20 s and at 30 s) on the
  free tier this morning; a one-sentence probe took 9.7 s. For local testing the answer model was
  switched to `gemini-3.5-flash-lite` in `.env.demo` only (reversible); citation validation is
  unchanged. All results above use the lite model.
- The worker exited twice on a brief Redis timeout (WSL); it now backs off and continues.
