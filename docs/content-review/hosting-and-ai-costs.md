# Hosting and AI cost estimate (not approved; the owner's budget is ₹0 for now)

Checked 2026-10-17 against provider pages. **Figures marked "verify" could not be read from an
official price table** (Render's pricing page renders in the browser only) and come from
Render's own docs and articles, which disagree in places. Nothing has been created or bought.

## Monthly fixed costs (demo scale)

| Item | Choice | Price | Source / status |
|---|---|---|---|
| API | Render web service, Starter (0.5 CPU, 512 MB) | $7 | render.com/docs/compute-plans — verify |
| Worker (documents + video) | Render background worker, Starter | $7 (Standard 1 CPU/2 GB: $25 if memory is short) | same — verify |
| PostgreSQL | Render Postgres Basic-256mb + 1 GB storage | $6–7 + $0.30 | Render articles disagree ($6 vs $7) — verify |
| Redis | Render Key Value 256 MB | $10 | Render guide — verify; Render's Oct-2026 price cut covers ≥ 1 GB plans only |
| Video storage | Bunny Storage, Standard, 1 region | $0.01/GB (min $1) | bunny.net/pricing/storage — official |
| Video delivery | Bunny CDN, Asia & Oceania | $0.03/GB (min $1) | bunny.net/pricing — official |
| Vector index | Chroma, local server (ADR 0017) | $0, no account | runs beside the API |
| (optional) | Chroma Cloud Starter | $5 free credits, then usage ($2.50/GiB written, $0.33/GiB-month stored); limits pause the service | trychroma.com/pricing — official |
| **Total fixed** | | **≈ $32–34/month (≈ ₹2,700–2,900)** | |

Assumptions: one region (Render Singapore availability not confirmed by an official page —
verify in the dashboard), no paid Render workspace seat, ≤ 2 GB of video, ≤ 30 GB/month of
video delivery.

## Usage costs (AI)

| Per answer (≈ 5,000 input + 1,000 output/thinking tokens) | Price | Per 1,000 answers |
|---|---|---|
| `gemini-3.8-flash` (until 31 Dec 2026: $0.75 in / $3.75 out per 1M) | ≈ $0.0075 | ≈ $7.50 (≈ $15 from 1 Jan 2027) |
| `gemini-3.5-flash-lite` ($0.30 / $2.50 per 1M) | ≈ $0.004 | ≈ $4 |
| Embeddings `gemini-embedding-2` ($0.20 per 1M) | Part III corpus ≈ 8,500 tokens once (< $0.01); queries negligible | — |

Free tier: no charge, but **Google may use prompts — including uploaded document text — to
improve its products**, and the Gemini API terms require users to be 18+. Under the ₹0 budget,
no billing is enabled; free-tier tests use public or synthetic content only. A Google Cloud
budget only sends alerts — it is not a hard cap — so it is not offered as a spending control.

Extra charges to watch: Render bandwidth beyond the plan allowance (verify), Postgres storage
growth, Chroma Cloud usage after its free credits (if Cloud is ever used), and
the higher Gemini price from January 2027.

## Can the proposed worker transcode video?

Measured here: 60 s of 1080p30 → 360p + 720p HLS took **25 s on one thread (0.42× realtime)**,
and the package verified (`app/media/hls.py`). A 0.5-CPU shared Starter worker is slower and
real footage is harder than a test pattern, so expect roughly 20–30 minutes for a 10-minute
video: acceptable for a few owner videos. Memory at 512 MB is the risk; if a transcode fails,
use a Standard worker for that run. ffmpeg must be present, so the worker is deployed as a
Docker image.

## Do signed URLs cover playlists and segments?

Yes, in Bunny's path-based ("directory") token form: the token is signed with
`token_path=/videos/<id>/<version>/`, so the master playlist, both rendition playlists and
every segment under that directory are authorised by one token, and players resolve segment
URLs relative to the playlist. `app/media/signing.py` reproduces Bunny's reference
implementation byte for byte (unit-tested), with a 15-minute maximum lifetime.

Sources: [Render compute plans](https://render.com/docs/compute-plans) ·
[Render Postgres instance types](https://render.com/docs/postgresql-legacy-instance-types) ·
[Render: hosting costs article](https://render.com/articles/how-much-does-cloud-application-hosting-cost-for-small-businesses) ·
[Render Key Value price change](https://render.com/blog/lower-prices-for-key-value-services) ·
[Render free tier](https://render.com/docs/free) · [Bunny CDN pricing](https://bunny.net/pricing/) ·
[Bunny Storage pricing](https://bunny.net/pricing/storage/) ·
[Bunny advanced token authentication](https://bunny.net/docs/cdn/security/token-authentication/advanced) ·
[Chroma pricing](https://www.trychroma.com/pricing) ·
[Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) ·
[Gemini API terms](https://ai.google.dev/gemini-api/terms)

## ₹0 options (current budget)

| Need | Free option | Limitation |
|---|---|---|
| Demo backend | Run locally (laptop) with the phone over USB (`adb reverse`) or the same Wi-Fi | Laptop must be on during the demo; no public URL |
| Hosted API | Render Free web service | Spins down after 15 min idle (~1 min cold start); 750 h/month |
| Worker (documents, video) | — | Render has **no free background worker**; run it locally |
| PostgreSQL | Render Free Postgres | Expires 30 days after creation; 1 GB |
| Redis | Render Free Key Value | In-memory only; lost on restart |
| Gemini | Free tier | Rate limits shown only in AI Studio; prompts may be used by Google |
| Chroma | Local server (no account) | Runs on the laptop / worker host; no free hosted tier needed |
| Video delivery | Local only | Bunny has a $1/month minimum per service: not ₹0 |

Recommendation at ₹0: a **local demo** (backend, worker, PostgreSQL, Redis, Chroma on the laptop),
Gemini free tier with public/synthetic content. Video storage/CDN cannot be
verified at ₹0 on Bunny; the transcode and signing are verified locally instead.
