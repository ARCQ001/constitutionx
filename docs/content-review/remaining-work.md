# Remaining work against 1 November 2026

Updated 1 Nov 2026, morning. Device: the POCO M4 Pro (serial 49MVGYPN5PVSSK8P), not yet connected today; nothing on it changed. One tracker for the whole project. Spending stays at ₹0.

"Working demo" means it runs on the demo backend with reviewed content. "Complete" means every required item is implemented, reviewed, published and phone-verified. Nothing below is phone-verified yet.

## Learn

| Item | State | Needs |
|---|---|---|
| Whole Constitution (P01–P39), 11 layouts | **Approved 31 Oct and published on the demo**: 624/624 entries served in printed order, 498 explanations (exactly the approved set), 11 layouts, offline pack hash-identical to the extraction (API check) | Phone check |
| Emulator check (demo backend, synthetic account) | **1 Nov: first run 32/32 flows, restart run 7/7, no Flutter errors; 25/25 texts hash-identical to the approved extraction** (`learn/gates/2026-11-01/`). The 31 Oct failures were in the harness (targets below the fold or behind a restored scroll position; one stale expectation), not in the app; the one app defect found (a stale keep-alive connection read as "offline") is fixed in `4f15d99`. Offline save (506 Articles, success shown only after storage), a failed save keeping the existing copy, offline reading of Articles, Schedules, explanations and layouts after a restart, bookmarks and "Continue reading" all pass | Phone check |
| Account isolation | Bookmarks are per account on the server (API tests); reading positions are stored on the device keyed by account; the offline pack is public text shared on the device. Checked on the emulator with one synthetic account only | A second account on the phone, if wanted |
| Official Hindi (D8) | Pending; no matching edition exists | An official edition |

## Constitution Amendment Acts

| Item | State | Needs |
|---|---|---|
| Migration 0014 | **Applied to the demo 31 Oct** | — |
| Extraction | 106 Acts, 502 sections, 0 extraction problems; SHA-256 `597d86c8…` | — |
| OCR against page images | **Done 1 Nov for every OCR Act** (15, 72, 75, 94, 96, 97, 98, 101, 102, 103, 105): margin headings, page heads, signatures and hand-written or typed notes removed and recorded; the Gazette's own misprints kept as printed and listed | — |
| Act 75 punctuation | "rent, its" settled from the approved Constitution's Article 323B(2)(h); no clearer official copy of the Act exists online (the Legislative Department's file is the Gazette copy; the National Portal's typed copy is withdrawn). Two marks in the amending words stay ambiguous | A clearer official copy, or your decision on each mark |
| Decision batch | `amendment-acts-batch-2026-11-01.md` (supersedes 31 Oct): **103 ready, 3 held** (15, 72, 75: ambiguous marks only), each with its decision fingerprint; exact text in the `.html` | Owner decisions |
| Publishing path | **Built and tested 1 Nov**: `record_owner_decision.py amendment_act`, `scripts/amendments/ledger.py` and `review.py` (`check`, `apply --dry-run`, `apply`). Tests: exact-version binding; stale, unchecked, wrong-file and unloaded decisions refused; a draft unlike the decided version refused; a disabled reviewer refused; idempotent; sections, links, bookmarks and the offline copy served once approved | After decisions: load the Acts as drafts on the demo, apply, phone check |

## Scenario Engine

| Item | State | Needs |
|---|---|---|
| Content | **D (Article 22) and R (Prime Minister rules) approved and served** 31 Oct | — |
| Retrieval | **Part III and Part V Articles 52, 53, 74–78 indexed** (40 chunks; your 1 Nov authorization). PM retrieval checked with relevant, missing-information and uncovered questions; threshold unchanged; outcomes still from the Rule Engine | The rest of the Constitution is not in retrieval (a separate decision) |
| Checks | API flows passed; emulator: see Role Play below (one harness covers both) | Phone check |

## Role Play

| Item | State | Needs |
|---|---|---|
| Content | **G (arrest, well), S (PM situations) and P (PM profile) approved and served** 31 Oct; written decisions on in the local `.env.demo` | — |
| Checks | Emulator 1 Nov (after the network fix): **first run 10/10, restart 2/2**. Citations from both engines open the reader on the cited Article with its text loaded; decision, offline retry, written decision, summary and resume after restart pass. XP once per scenario: 10 completed sessions for the synthetic account, one 15 XP event per scenario (both 31 Oct), none added on 1 Nov | Phone check |

## Prime Minister coverage (agreed scope, tracked)

Served today: Articles 74, 75 and 78 only, as 5 rule actions in the Scenario Engine and 3 Role Play situations with written decisions. **This is not coverage of every Prime Minister power.** Still to do (rules, situations and owner review):

- Constitution Articles, all now approved and served in Learn: 85 (sessions, prorogation, dissolution); 86–88; 111; 112–117; 123 (ordinances); 352, especially (3); 356; 360; 72 (pardons, on advice).
- Schedules: Second (salaries), Third (oaths), Tenth paragraph 2 (cited by 75(1B)).
- Procedural rules, each needing an approved official source first: the Government of India (Transaction of Business) and (Allocation of Business) Rules under Article 77(3); the Lok Sabha Rules of Procedure on confidence and no-confidence motions.

## Known limits

- Redis fails closed by design (ADR 0011, B12: 1 s timeouts, no retries). Under heavy local load a request can briefly return "service unavailable" (seen once in a Learn search during an emulator run on 1 Nov). Changing it is your decision.
- An Act section that inserts a whole Part (for example Act 97's Part IXB) links no provision: the links name Articles and Schedules only.

## Visuals (two separate approved requirements)

| Item | Requirement | State |
|---|---|---|
| UI polish | §27 (REQ-UIX-001–015); known item: a wide table's first columns scroll out of view | Polish pass not done |
| Diagrams | §20, REQ-VIS-001–007 | Schema only: no API, screens or reviewed data (about 2 days plus review) |
| Video | §10.4 | Local media server only; hosted storage needs a paid account |

## Phone (POCO)

Install the normal APK **`ConstitutionX-normal-2026-11-01-ab72d236.apk`** (in Downloads; profile build; app code changed since 31 Oct: the keep-alive fix; same signing key as the installed app) with `adb -s 49MVGYPN5PVSSK8P install -r` (data kept). Start the demo with `start-demo.ps1`, then run the Learn, Scenario and Role Play checks on the phone. No uninstall, no clear-data, no test runner that uninstalls.

## Other decisions

- [ ] **K.** Keystore backup confirmation
- [ ] **L.** Paid hosting (out of scope at ₹0)
