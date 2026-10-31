# Delivery plan — final review 23 October 2026

Written 2026-10-17 from the repository at `e421e8f`; revised the same day for D1–D6, the AI
Teacher addendum and the work done since; revised 2026-10-18 for the **₹0 additional-spend rule**.
Spec `docs/purpose.md` is v3.4.1 (owner decision 2026-10-18: Chroma replaces Pinecone, ADR 0017).
The AI Teacher contract changes (C1–C13, ADR 0016) stay **proposed**, except local OCR (C4 option O2),
which the owner approved. Pending decisions: `decision-packet-0010-d7.md`. "Works" means
against the real backend, with evidence of the kind named. **Backend tests and a signed APK are
not device verification**; the "Device-verified" column only records checks on the phone.

## Required acceptance checklist (23 Oct) — every module below is required

| # | Module | Implemented + tested | On demo backend | Device-verified | Remaining | Blocked by |
|---|---|---|---|---|---|---|
| 1 | Auth / Profile / account safety | Yes | Yes | Sign-in, reopen | Purge job must also delete AI vectors | — |
| 2 | Articles (Part III, 30) | Yes | Yes (intact after 0009) | List, detail, complete, reopen | Search/filter, offline cache | — |
| 3 | Learn (8 groupings) | Yes | Drafts, not served | No | Owner source review (Module 1 presented) | Owner review |
| 4 | Progress / XP | Yes | Yes (XP 10 intact after 0009) | XP, reopen | — | — |
| 5 | Quiz | Yes | 10 drafts, not served | No | Owner decisions | Owner review |
| 6 | Visual Learning — diagrams | Schema only | No | No | API, screens, reviewed data | Owner review of data |
| 7 | Visual Learning — video | Transcode (2 renditions, verified with real ffmpeg) + signed directory URLs (matches Bunny reference) | No | No | Storage adapter, upload→job→publish API, captions/transcript gate, playback + watch progress, player | Owner's video + captions; storage account |
| 8 | Scenario Engine (§18 full) | Rule Engine (33 tests incl. property test) + LangGraph graph (5 tests) + retrieval on real Chroma (tested) | No | No | API + screens; reviewed scenarios and rules | **D7**; Gemini key |
| 9 | Role Play | Backend + Flutter screens + loader/ledger (5 DB tests) + 2 drafts | 0009 applied; 2 drafts loaded, not served | No | Owner review of the 2 drafts, then phone check | Owner review |
| 10 | **AI Teacher** | LangGraph Q&A + documents on **Chroma** (local server running; Cloud supported); local OCR (Tesseract eng+hin) verified on a real scanned page; real-Chroma tests: ingestion, isolation, restart persistence, idempotent upsert, deletion, expiry, worker-restart recovery; eval set (54 answerable + 12 refusals + 5 adversarial) and calibration script; device: honest unavailable state | No (0010 not applied; AI off) | Unavailable state only | Gemini key in `.env.demo`; index Part III; calibrate threshold; live answers; phone flow | Gemini key; C1–C13; migration 0010 |
| 11 | Premium UI / performance | Design system, screens | — | Partial | Phone measurements vs §30 | Phone |
| 12 | Hosted HTTPS backend | Config only | No | No | ₹0 plan: local demo over USB/Wi-Fi; paid hosting not approved | Budget (₹0) |
| 13 | Release signing | Done | — | — | Keystore backup | Owner confirms |

Roadmap (outside the 23 Oct scope): Cases, Institutions, Concepts screens; Search; Analytics;
Achievements; Notifications; Recommendations; Bookmarks.

## AI Teacher acceptance criteria

1. English, Hindi and Hinglish questions answered with visible citations (Article + page).
2. Uncovered questions refused (422) with no model call when nothing qualifies.
3. Follow-ups continue the thread; ambiguous ones get a clarifying question.
4. PDF upload → processing → ready/failed with an honest reason; answers cite file and pages,
   labelled "Your document — not verified law".
5. Cross-user isolation and deletion with vector cleanup (tested with fakes; live check pending).
6. Injected instructions in documents do not change behaviour (tested; live eval pending).
7. Latency, tokens and embedding calls recorded per answer; report control on every answer.
8. Final: real Gemini call, real PDF, physical phone — **not done yet**.

## Owner decisions

| | Decision | Status |
|---|---|---|
| D1 | Role Play review/versioning (0009) | Approved; **applied to demo DB** (backup + byte-identical existing rows) |
| D2 | Role Play XP 15 once | Approved; done |
| D3 | Full Scenario Engine | Approved; engine + graph + Chroma retrieval done; needs D7 and key |
| D10 | Vector store | **Chroma** (owner decision 2026-10-18, ADR 0017); local mode verified at ₹0; Cloud only after billing/credit check |
| D11 | Scanned PDFs | **Local OCR** (owner-approved direction); implemented and verified |
| D4 | Video pipeline, ffmpeg | Approved; ffmpeg 9.0.2 installed and used in tests |
| D5 | Hosting proposal, keystore | Proposal updated with official prices; keystore done |
| D6 | AI Teacher contract (C1–C13) | **Proposed**; code exists uncommitted, test DB only; spec restored; C4 (OCR: O1/O2/O3) open |
| D7 | Scenario review columns (like 0009 for Role Play) | **Needed** |
| D8 | Apply migration 0010 to the demo DB | **Needed**, separately from 0009 (not authorized) |
| D9 | Budget | ₹0 additional: local demo, Gemini free tier and Pinecone Starter with public/synthetic content; hosting quote not approved |

## Milestones (revised)

| Date | Target |
|---|---|
| 17 Oct | Done: 0009 on demo; Role Play mobile + tooling + drafts; AI Teacher backend + mobile; Rule Engine; Scenario graph; HLS + signing |
| 18 Oct | After keys: index Part III, live Gemini/Pinecone check, model comparison on the eval set; apply 0010 (D8); Role Play on the phone after review |
| 19 Oct | Eval set ≥ 50 + adversarial suite live; Scenario API + screens (after D7) |
| 20 Oct | Video: storage adapter + upload/publish/playback API + player (after storage account + video) |
| 21 Oct | Hosting deploy config (Docker), phone performance measurements, UI polish |
| 22 Oct | Integration fixes, physical-phone verification of every module, release build, rehearsal |
| 23 Oct | Presentation |

## Threatened milestones

- **AI Teacher live verification (18–19 Oct)** depends on the Gemini key and Pinecone index.
  Recovery: everything else is built and tested with fakes, so it needs only the keys, about
  30 minutes of indexing and checks, then the phone.
- **Scenario Engine (19 Oct)** depends on D7 and reviewed rules. Recovery: approve D7 now; I
  draft 1–2 scenarios with rules for your review in short batches, like Role Play.
- **Video (20 Oct)** depends on the video file, captions/transcript and a storage account.
  Recovery: if they are not ready by 20 Oct, show the verified transcode + signing as
  implemented-not-published. Never faked.
- **Role Play / Learn / Quiz on the phone** depend on your reviews. Recovery: short batches
  (one scenario or module at a time).
