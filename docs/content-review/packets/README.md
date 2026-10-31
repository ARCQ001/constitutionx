# Review packets

Each packet is a static page for the Content Reviewer. A packet is not a decision. Decisions are recorded only by the reviewer, in the ledgers under `backend/data/processed/reviews/`, against the review fingerprint printed in the packet. No agent writes a ledger.

| Packet | Content | Review fingerprint | Status |
|---|---|---|---|
| `prime-minister-review-r3.html` | Prime Minister profile, three situations (calculated Council size; both duties in situation 3) and 14 rules | profile `7433b777cc3940ca…`, situations `a7e3539f30231c91…`, rules `92d4717a994c119c…` (full values in the review batch) | current, unreviewed |
| `prime-minister-review-r2.html` | Prime Minister, revision 2 | situations `41a51375…`, rules `6d8ff08b…` | **superseded 2026-10-20** |
| `prime-minister-review-r1.html` | Prime Minister, revision 1 | `7ac3b612…`, `9212c3eb…`, `aae4f982…` | **superseded 2026-10-19** |
| `scenario-review-r2.html` | Scenario `scn-arrest-article-22`, version 2 | `c54a28e53c6658984aa19f89b6c5bf2b46ca6148c3167797020a3ee4c60ad4cc` (tooling) | current, unreviewed |
| `scenario-review-r1.html` | Scenario, revision 1 | `ed48e5fb…` (canonical JSON only, before the tooling existed) | **superseded 2026-10-19** |
| `role-play-review-r2.html` | Role Play arrest and well scenarios | arrest `81effc12ba3fbfd3…`, well `e79270d57c34161d…` (they replaced `8af2440a…` and `1ea2675e…`) | current, unreviewed |
| `right-to-freedom-review-r4.html` | Right to Freedom grouping record (Articles 19–22) | see packet (grouping unchanged since revision 3) | current, unreviewed |
| `right-to-freedom-review-r3.html` | Grouping record, revision 3 | — | **superseded 2026-10-19** (stale lesson statements) |
| `right-to-freedom-lesson-r3.html` | Right to Freedom **lesson** (readable sections) | `0e6d9a97cc254d7fa17c11eedfdb7e7a2f8027358ebfb4a0d5fe15d8cfb5f7d9`; wording diff in `right-to-freedom-lesson-r2-to-r3-diff.md` | current, unreviewed |
| `right-to-freedom-lesson-r2.html` | Lesson, revision 2 | `24f52c7d…` | **superseded 2026-10-19** |
| `right-to-freedom-lesson-r1.html` | Lesson, revision 1 | `f333387f…` (packet-computed, before the lesson tooling) | **superseded 2026-10-19** |

The grouping record and the lesson are separate reviews: approving one does not approve the other.
| `review-batch-2026-10-19.html` | Every pending decision, with full fingerprints and the reply that records each | — | current (revision 2, 20 Oct) |
