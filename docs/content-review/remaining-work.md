# Remaining work against 1 November 2026

Updated 31 Oct 2026, evening. Device: the POCO M4 Pro (serial 49MVGYPN5PVSSK8P), connected later; nothing on it changed tonight. One tracker for the whole project. Spending stays at ₹0.

"Working demo" means it runs on the demo backend with reviewed content. "Complete" means every required item is implemented, reviewed, published and phone-verified. Nothing below is phone-verified yet.

## Learn

| Item | State | Needs |
|---|---|---|
| Whole Constitution (P01–P39), 11 layouts | **Approved 31 Oct and published on the demo**: 624/624 entries served in printed order, 498 explanations (exactly the approved set), 11 layouts, offline pack hash-identical to the extraction (API check) | Phone check |
| Emulator check (demo backend, synthetic account) | 31 Oct: 26/31 + 4/6 flows passed; 18/18 texts hash-identical to the approved extraction (3 read offline); Part V Articles and all 11 layouts passed (`learn/gates/2026-10-31/README.md`) | Diagnose the failed "offline reading" step (after three offline reads succeeded), "save for offline reading" and "timed scrolling"; update two stale harness checks (hub tiles below the fold; "Continue learning"); phone check |
| Official Hindi (D8) | Pending; no matching edition exists | An official edition |

## Constitution Amendment Acts

| Item | State | Needs |
|---|---|---|
| Migration 0014 | **Applied to the demo 31 Oct** (explicit revision, fresh backup, schema identical to the rehearsal) | — |
| Extraction | 106 Acts, 498 sections. 31 Oct: extractor defect fixed (1,845 words restored in 84 Acts); Acts 7, 73, 74 boundaries re-cut against the page images; Act 73's file omits the opening lines of sections 3 and 4 (source defect, disclosed) | — |
| OCR against page images | Acts 94, 96, 98 checked | **Acts 15, 72, 97, 101, 102, 103, 105 (22 pages)**: about 2–3 h; Act 75: three ambiguous marks need a cleaner copy or your decision |
| Decision batch | `amendment-acts-batch-2026-10-31.md`: 98 ready, 8 held | Owner decisions |
| Publishing path | Draft loader and API/screens built and tested; **no Acts review ledger or apply step** | Build the ledger and apply step (about half a day), then load and apply the decided Acts; phone check |

## Scenario Engine

| Item | State | Needs |
|---|---|---|
| Content | **D (Article 22) and R (Prime Minister rules) approved and served** 31 Oct | — |
| Retrieval | Part III indexed (33/33 chunks). Part V is not in the retrieval corpus, so PM analyses carry rule citations but no AI explanation paragraph | Owner decision on indexing Part V (or the whole Constitution) for retrieval; then chunk, embed on the free tier and verify |
| Checks | API flows (synthetic input, free tier) passed; emulator 31 Oct: list, Article 22 analysis with a citation opening the reader, PM missing facts, offline error and retry all passed | Phone check |

## Role Play

| Item | State | Needs |
|---|---|---|
| Content | **G (arrest, well), S (PM situations) and P (PM profile) approved and served** 31 Oct; written decisions linked for the PM scenario and switched on in the local `.env.demo` | — |
| Checks | API flows passed (duplicate key replayed, reused key refused, resume, XP once, written decision assessed); emulator 31 Oct: 10/10 + 2/2 flows (profile, predefined and written decisions, summary, resume after restart, XP once) | Phone check |

## Prime Minister coverage (agreed scope, tracked)

Served today: Articles 74, 75 and 78 only, as 5 rule actions in the Scenario Engine and 3 Role Play situations with written decisions. **This is not coverage of every Prime Minister power.** Still to do (rules, situations and owner review):

- Constitution Articles, all now approved and served in Learn: 85 (sessions, prorogation, dissolution); 86–88; 111; 112–117; 123 (ordinances); 352, especially (3); 356; 360; 72 (pardons, on advice).
- Schedules: Second (salaries), Third (oaths), Tenth paragraph 2 (cited by 75(1B)).
- Procedural rules, each needing an approved official source first: the Government of India (Transaction of Business) and (Allocation of Business) Rules under Article 77(3); the Lok Sabha Rules of Procedure on confidence and no-confidence motions.

## Visuals (two separate approved requirements)

| Item | Requirement | State |
|---|---|---|
| UI polish | §27 (REQ-UIX-001–015); known item: a wide table's first columns scroll out of view | Polish pass not done |
| Diagrams | §20, REQ-VIS-001–007 | Schema only: no API, screens or reviewed data (about 2 days plus review) |
| Video | §10.4 | Local media server only; hosted storage needs a paid account |

## Phone (POCO)

Install the normal APK (`ConstitutionX-normal-2026-10-31-a0289f0a.apk`, unchanged app code; same signing key as the installed app) with `adb -s 49MVGYPN5PVSSK8P install -r` (data kept). Start the demo with `start-demo.ps1` (verified end to end on 31 Oct: ready in 29 s, no migration, revision 0014 unchanged), then run the Learn, Scenario and Role Play checks on the phone. No uninstall, no clear-data, no test runner that uninstalls.

## Other decisions

- [ ] **K.** Keystore backup confirmation
- [ ] **L.** Paid hosting (out of scope at ₹0)
