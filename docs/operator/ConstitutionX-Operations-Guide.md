# ConstitutionX — Setup aur Operations Guide (Hinglish)

Version: 1 Nov 2026. Yeh guide Claude ke bina use karne ke liye hai — laptop restart ho, Claude ki usage limit khatam ho, ya koi naya phone add karna ho. Har command is project mein test ki gayi hai, jab tak "(test nahi hua)" na likha ho.

> **Owner/operator steps** (aap, laptop par) aur **user steps** (phone par app use karne wala) alag likhe gaye hain.
> Is guide mein koi password, API key, token ya test credential nahi hai.

---

## Quick start (1 page)

**Laptop (operator):**

1. Laptop on karo, Wi-Fi se connect karo (wahi Wi-Fi jis par phone hai).
2. PowerShell kholo (Start → "PowerShell").
3. Project folder mein jao aur launcher chalao:

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30
powershell -ExecutionPolicy Bypass -File .\start-demo.ps1 -Lan
```

4. Last mein green box mein **"Phone server address: http://192.168.x.x:8000"** dikhega. Ise note karo.
5. Check karna ho to: `powershell -ExecutionPolicy Bypass -File .\health-demo.ps1`

**Phone (user):**

1. ConstitutionX app kholo → Sign in screen par **Server … Change** dabao.
2. Laptop wala address daalo (jaise `http://192.168.1.5:8000`) → **Test connection** → **Save**.
3. App ko poori tarah band karo (recent apps se hatao) aur dobara kholo.
4. **Create account** se account banao ya sign in karo.

**Band karna:** `powershell -ExecutionPolicy Bypass -File .\stop-demo.ps1` (data safe rehta hai).

---

## Service aur port table

| Service | Port / jagah | Kaun start karta hai | Network par khula? |
|---|---|---|---|
| PostgreSQL 18 (`postgresql-x64-18`) | 1986 | Windows service, apne aap (Automatic) | Nahi — firewall mein koi rule nahi |
| Redis | WSL `Ubuntu-24.04` ke andar, db 1 | launcher (WSL keepalive + `redis-server` service) | Nahi |
| Chroma (vector store) | 127.0.0.1:8001 | launcher | Nahi (sirf laptop) |
| ConstitutionX API (backend) | 8000 | launcher | USB mode: nahi; `-Lan` mode: haan, sirf Private network + local subnet |
| Media server (video) | 8002 | launcher | USB mode: nahi; `-Lan` mode: haan, sirf signed URLs |
| Worker (video transcoding, documents) | — | launcher | — |

Configuration file: `backend\.env.demo` (isko kabhi share mat karo). Isme yeh variables hain (sirf naam):
`APP_ENV, DATABASE_URL, DEMO_DATABASE_URL, REDIS_URL, JWT_SECRET, IDENTIFIER_HASH_SECRET, GEMINI_API_KEY, GEMINI_MODEL, MEDIA_STORAGE_PROVIDER, MEDIA_LOCAL_ROOT, MEDIA_CDN_BASE_URL, MEDIA_SIGNING_KEY, MEDIA_SIGNED_URL_TTL_SECONDS, FFMPEG_PATH, FFPROBE_PATH, RATE_LIMIT_ENABLED, AI_TEACHER_ENABLED, AI_DOCUMENTS_ENABLED, SCENARIO_AI_ENABLED, ROLE_PLAY_CUSTOM_DECISIONS_ENABLED` (aur kuch tuning values).

---

## A. Abhi kya-kya kaam karta hai (coverage) aur limitations

| Module | Abhi kya hai (1 Nov, demo par served) |
|---|---|
| Learn | Poora Constitution: 624 entries (506 Articles), 498 explanations, 11 structured layouts. Sab 506 Articles sahi Part ke neeche; 34 omitted Articles "Omitted" ke saath dikhte hain. Official text, source notes aur explanation alag-alag. |
| Amendment Acts | 103 Acts published (486 sections), poora searchable text — koi Act sirf image ke roop mein count nahi hua. **Acts 15, 72 aur 75 held** hain: official copy mein kuch punctuation marks (full stop ya comma) saaf nahi hain aur behtar official copy nahi mili. |
| Real-life scenarios | 53 cases (rights, citizenship, chunav aur legislative process, Union/State institutions, local government, emergency). Rules deterministic hain; AI sirf facts nikalta aur explain karta hai. |
| Role Play | 54 scenarios, 13 roles (11 ke source-cited profiles: Prime Minister, President, Governor, Chief Minister, Speaker, Chief Election Commissioner, CAG, Attorney-General, Sarpanch, Municipal Chairperson, High Court Chief Justice). |
| AI Teacher / Documents | Sources ke saath jawab; internet + Gemini quota chahiye. |
| Quizzes, Videos, Profile | Chalte hain; videos ke liye media server (launcher start karta hai). |

**Known limitations:**
- Sarpanch aur Municipal Chairperson ko Constitution mein lagbhag koi personal power nahi milti; unki asli powers State laws se aati hain jo sources mein nahi hain — isliye unke scenarios limits par focus karte hain.
- Article 320(3) ka source text adhoora hai (koi case use cite nahi karta); Tenth Schedule paragraph 6 source data mein nahi hai; Articles 124, 217, 222 ke text mein NJAC wala wording hai (naye content ne us par bharosa nahi kiya).
- Prime Minister coverage: Articles 74, 75, 77, 78, 85, 88, 123, 352, 356 ke scenarios; har PM power cover nahi hai, aur powers sahi holder (President/Council/Parliament) ko di gayi hain.
- Physical phone par Wi-Fi verification abhi pending hai (POCO connect hone par).
- Yeh local development build hai (profile, debug key) — Play Store release nahi.


---

## B. Laptop services start / stop karna (operator)

### B1. Laptop restart ke baad — normal tareeka

1. PostgreSQL apne aap start hota hai (Windows service). Kuch karna nahi.
2. PowerShell kholo:

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30
# same Wi-Fi par phone (bina USB):
powershell -ExecutionPolicy Bypass -File .\start-demo.ps1 -Lan
# ya USB cable wala purana tareeka (adb reverse, POCO):
powershell -ExecutionPolicy Bypass -File .\start-demo.ps1
```

Launcher yeh order follow karta hai: WSL + Redis → Chroma → Backend (port 8000) → Media server (8002) → Worker → readiness check → (Lan mode mein) phone address. Jo already chal raha hai use chhod deta hai, isliye dobara chalana safe hai. Yeh kabhi migration nahi chalata aur data/quota reset nahi karta.

Successful output ka example (tested, 1 Nov):

```
Wi-Fi mode: Ethernet on 'BGI GROUP' (Public), laptop address 192.168.12.52
1/7 WSL (Redis)
   Redis service active
2/7 Chroma on 127.0.0.1:8001 (private)
3/7 Demo backend on 0.0.0.0:8000 (no migration)
4/7 Media server on 0.0.0.0:8002 (signed video only)
5/7 Background worker (video transcoding, documents)
6/7 Waiting for the backend to be ready
   backend ready (database, cache and vector store up)
7/7 Same-Wi-Fi check
   the API answers at http://192.168.12.52:8000 (200)
   Phone server address:  http://192.168.12.52:8000
```

### B2. Health check (kuch change nahi karta)

```powershell
powershell -ExecutionPolicy Bypass -File .\health-demo.ps1
```

Har service ki ek line dikhegi: PostgreSQL, Redis, Chroma, Backend, Media server, Worker, Readiness, Wi-Fi address, Firewall rules.

### B3. Band karna (data safe)

```powershell
powershell -ExecutionPolicy Bypass -File .\stop-demo.ps1
```

Sirf ConstitutionX ke processes band hote hain (backend, media server, worker, Chroma, WSL keepalive). PostgreSQL chalta rehta hai. Worker ka adhoora job agli baar worker start hone par dobara queue ho jata hai.

### B4. Agar launcher fail ho — har service manually (alag PowerShell window mein)

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\backend
# 1. Redis (WSL) ko jagaye rakho (yeh window khuli rakho)
wsl -d Ubuntu-24.04 -e sleep infinity
# 2. Redis service check / start
wsl -d Ubuntu-24.04 -e systemctl is-active redis-server
wsl -d Ubuntu-24.04 -u root -e systemctl start redis-server
# 3. Chroma
.\.venv\Scripts\chroma.exe run --path data/chroma --host 127.0.0.1 --port 8001
# 4. Backend (USB mode: --host 127.0.0.1; Wi-Fi mode: --host 0.0.0.0)
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
# 5. Media server (Wi-Fi mode mein pehle: $env:CX_LAN_MEDIA_BASE_URL = "http://<laptop-ip>:8002" aur --host 0.0.0.0)
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m scripts.local_media_server --host 127.0.0.1 --port 8002
# 6. Worker
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m app.workers.run
```

Wi-Fi mode mein backend aur media server dono shuru karne se pehle usi window mein `$env:CX_LAN_MEDIA_BASE_URL = "http://<laptop-ip>:8002"` set karo, warna video links phone par nahi khulenge.

Ready check: browser ya PowerShell mein `http://127.0.0.1:8000/api/v1/health/ready` → `"status":"ready"` aur cache, database, vector_store sab `up`.

---

## C. Same Wi-Fi par bina USB (operator + user)

**Ek baar ka setup (operator, administrator chahiye):**

1. Windows: Settings → Network & internet → Wi-Fi → apna network → **Network profile type: Private** (sirf apne bharose wale ghar/office Wi-Fi par).
2. Administrator PowerShell (right-click → Run as administrator):

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30
powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1
```

Yeh sirf do rules banata hai: TCP 8000 (API) aur TCP 8002 (video), sirf Private network aur local subnet ke liye. Firewall on rehta hai, router par koi port forwarding nahi, database/Redis/Chroma kabhi nahi khulte.

> Note: is laptop par pehle se `python.exe` ke purane rules hain jo **Public** network par kisi bhi port ko allow karte hain (kisi purane "Allow access" prompt se). Unki wajah se Wi-Fi mode public network par bhi dikh sakta hai. Inhe band karna optional hai (baaki Python programs par bhi asar padega):
> `powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1 -DisablePythonPublicRules`

**Har baar (operator):** `start-demo.ps1 -Lan` → green box ka address phone par daalo.

**Phone par (user):** Sign in screen (ya sign-in ke baad Profile) → **Server: … Change** → address → **Test connection** → **Save** → app poori tarah band karke dobara kholo.

Zaroori baatein:
- Laptop aur saari services chalti rehni chahiye. Laptop sleep/band = app ko server nahi milega.
- Live AI (AI Teacher, scenario analysis, written decisions) ke liye **laptop par internet** chahiye (Gemini).
- Learn ka downloaded offline copy (Learn → Save for offline reading) server ke bina bhi padha ja sakta hai; baaki sab server maangta hai.
- Yeh **local hosting** hai — sirf usi Wi-Fi par chalta hai, internet par public deployment nahi hai.
- Guest/public Wi-Fi aksar devices ko aapas mein baat nahi karne deta (**client isolation**). Aisa ho to ghar ka Wi-Fi ya phone hotspot use karo (laptop ko hotspot se connect karo).
- USB wala tareeka (`start-demo.ps1` bina `-Lan`) fallback ke roop mein abhi bhi kaam karta hai.

---

## D. Wi-Fi ya laptop ka IP badal jaye

1. Laptop par: `start-demo.ps1 -Lan` dobara chalao (ya `health-demo.ps1`) — naya address green box / "Wi-Fi address" line mein dikhega.
2. Agar backend pehle se USB mode (127.0.0.1) mein chal raha tha to launcher bolega "close the backend window, then run this again with -Lan" — `stop-demo.ps1` chalao, phir `start-demo.ps1 -Lan`.
3. Phone par: Server → Change → naya address → Save → app band karke kholo.
4. Naye network ko bhi Private banana padega (C, step 1). Firewall rules dobara banane ki zaroorat nahi.

---

## E. Doosre phone par APK install / update (user)

APK: `ConstitutionX-normal-2026-11-01-4f23cee5.apk` (laptop par `C:\Users\Dell\Downloads\` mein). Ise USB/Drive/WhatsApp-file se phone par bhejo — sirf apne bharose ke source se.

- Android **7.0 ya naya** chahiye (minSdk 24, target 36).
- Phone par file kholo → "Install unknown apps" permission maange to us app (Files/Chrome) ke liye **Allow from this source** on karo → Install.
- Yeh **local development build** hai (profile mode, Android debug key se signed) — Play Store production release nahi.
- **Update:** naya APK usi tarah install karo; same signing key hone se data (account, progress) bana rehta hai. **Uninstall mat karo** — uninstall karne par phone ka saved data mit jata hai. POCO par USB se: `adb -s 49MVGYPN5PVSSK8P install -r <apk>`.
- Install ke baad: Server address set karo (C), phir account banao.

---

## F. Naya user: registration aur roz ka use (user)

**Account banana:** Sign in → **Create account** → Email, Password (12 se 128 characters), Display name (optional). Email verification aur "forgot password" is project mein **nahi** hai — password yaad rakho. Account delete Profile se hota hai (30 din tak restore ho sakta hai).

**Modules:**

| Module | Kya karta hai | Kya chahiye |
|---|---|---|
| Learn / Articles | Poora Constitution (624 entries), explanations, bookmarks, reading position, text size, search | Server; offline copy save karne ke baad bina server padh sakte ho |
| Amendment Acts | 103 Acts ka text, search, bookmarks, offline | Server (offline copy ke baad offline) |
| Real-life scenarios | Apni situation likho → rules check, citations | Server + laptop par internet (Gemini) |
| Role Play | 54 scenarios, 13 roles, decisions, summary, XP | Server; "Write your own decision" ke liye internet |
| AI Teacher / Documents | Sources ke saath sawal-jawab, PDF upload | Server + internet; document ka text AI service ko jata hai |
| Quizzes, Videos, Profile | Quiz, video (seek/resume/captions), profile/export | Server (video ke liye media server) |

**Kaun sa data laptop se bahar jata hai:** AI Teacher ke sawal, scenario mein likhi situation, written decisions aur upload kiye document ka text Google Gemini (free tier) ko jata hai. Documents screen par notice: free service par text service sudharne ke liye use ho sakta hai — sirf public/sample PDFs upload karo. Baaki sab (account, progress, bookmarks) laptop ke database mein rehta hai.

Sign out: Profile → Sign out (server par session khatam ho jata hai).

---

## G. Apna video add karna (operator) — Claude ke bina

Tool: `backend\scripts\video_ingest.py`. Laptop par launcher chal raha ho (worker + media server zaroori). Sample files: `docs\operator\video-sample\sample.en.vtt`, `sample.transcript.json`.

**1. Files taiyar karo:** master video (`.mp4/.mov/.mkv/.m4v/.webm`), captions **WebVTT** (`.vtt`, video ki length ke andar), optional transcript JSON (`[{"start":0,"end":5,"text":"..."}]`; na do to captions se banta hai), optional poster `.jpg`. SRT ho to: `ffmpeg -i in.srt out.vtt`.

**2. Check (dry run) aur add:**

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\backend
$RUN = ".\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m scripts.video_ingest"
Invoke-Expression "$RUN add --file D:/videos/article21.mp4 --title 'Article 21 explained' --description 'Short description' --topic fundamental-rights --language en --articles 21,21A --source-authority 'Your name' --source-document 'Own recording' --licence-note 'Recorded by the owner' --captions D:/videos/article21.en.vtt --dry-run"
```

Dry run sab check karta hai (video chalti hai ya nahi, topic, language `en`/`hi`, Article Learn mein published hai ya nahi, captions valid hain ya nahi). Theek ho to `--dry-run` hata kar wahi command chalao → video id milega aur transcoding queue ho jayegi. Same file dobara add karne par kuch duplicate nahi banta.

**3. Status dekho:** `Invoke-Expression "$RUN status --id <video-id>"` → `processing ready` hone tak (worker ffmpeg se HLS banata hai; 16 second ki clip ~1 minute mein ready hui).

**4. Poster (optional):** `Invoke-Expression "$RUN poster --id <video-id> --file D:/videos/poster.jpg"`

**5. Khud check karo** (video, captions, transcript sahi hain), phir **publish** (yeh owner ka faisla hai):

```powershell
Invoke-Expression "$RUN publish --id <video-id> --reviewer <aapka-app-email> --confirm"
```

Publish ke liye zaroori: `processing ready`, us language ke captions + transcript, aur reviewer ek active app account. Tabhi video app mein dikhta hai.

**6. Phone par check:** Videos → video → play, seek, band karke dobara kholo (resume), captions aur transcript.

**7. Fail ho jaye to:** `Invoke-Expression "$RUN retry --id <video-id>"` (failed job dobara queue; ready video ko chhoota nahi; worker adhoora package pehle hata deta hai). Worker logs: worker ki PowerShell window.

**Limits samjho:**
- **Claude usage limit:** is tool aur video services ko Claude ki zaroorat nahi — sab local chalta hai.
- **Gemini quota khatam:** video ingestion par asar nahi (captions/transcript aap khud dete ho, koi AI call nahi). Sirf AI Teacher/scenario/written decisions ruk jate hain jab tak quota wapas na aaye — quota reset ya bypass mat karo.
- **Storage/upload limit:** videos `backend\data\media` mein laptop disk par jaate hain; disk bharne par purani masters hata kar jagah banao (database se mat chhedo).

Test (1 Nov): ek synthetic test clip (`synthetic-operator-test`, educational nahi) se add → transcoding → ready → poster → publish-guard (bina `--confirm` refuse) test hua. Synthetic clip publish **nahi** ki gayi; isliye `publish` ka success path live data par test nahi hua.

---

## H. Common problems: symptom → check → fix

| Symptom | Check | Fix |
|---|---|---|
| App: "You're offline" / server nahi mila | `health-demo.ps1` → Backend, Readiness | `start-demo.ps1 -Lan`; phone par Server address sahi hai? |
| Readiness: cache down | `wsl -d Ubuntu-24.04 -e systemctl is-active redis-server` | `start-demo.ps1` dobara (WSL keepalive + Redis start) |
| Port already in use (8000/8001/8002) | `Get-NetTCPConnection -State Listen -LocalPort 8000` | `stop-demo.ps1`, phir start; kisi aur program ka ho to use band karo |
| Phone par connect nahi hota, laptop par chalta hai | `health-demo.ps1` → Wi-Fi address reachable? Network profile Private? Firewall rules 2 of 2? | Network Private karo, `lan-firewall.ps1` (admin), same Wi-Fi, guest Wi-Fi nahi (client isolation) |
| Launcher: "listening on 127.0.0.1 only (USB mode)" | — | `stop-demo.ps1` → `start-demo.ps1 -Lan` |
| Video "processing" mein atka | `health-demo.ps1` → Worker | `start-demo.ps1` (worker start); fail ho to `video_ingest retry` |
| Video nahi chalta phone par | Media server 0.0.0.0:8002? Launcher `-Lan` se chala? | `stop-demo.ps1` → `start-demo.ps1 -Lan` (video links laptop IP ke naam se bante hain) |
| AI jawab nahi deta / "service unavailable" | Laptop par internet? Gemini quota? | Internet check; quota agle din wapas aata hai — bypass mat karo. Learn, Role Play (predefined), Acts chalte rehte hain |
| "Session expired" | — | Dobara sign in (data safe rehta hai) |
| Laptop restart / beech mein band | — | `start-demo.ps1 -Lan`; worker adhoore jobs khud dobara uthata hai |
| Too many requests (429) | Rate limit (jaise Role Play: 60 decisions/ghanta) | Thoda ruko; limit badhao mat |

**Claude limit ≠ Gemini quota ≠ backend failure:** Claude sirf coding assistant hai (app chalane ke liye zaroori nahi). Gemini quota sirf live AI features rokta hai. Backend failure mein `health-demo.ps1` batata hai kaunsi service down hai.

---

## Naya APK banana (operator)

Purana APK use karna: code nahi badla to wahi APK install karo. Code badla to naya banao:

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\mobile
flutter build apk --profile --dart-define=API_BASE_URL=http://127.0.0.1:8000 --dart-define=APP_ENV=development
# output: mobile\build\app\outputs\flutter-apk\app-profile.apk
```

Install se pehle signing check (same key = data bana rahega):

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\build-tools\36.0.0\apksigner.bat" verify --print-certs mobile\build\app\outputs\flutter-apk\app-profile.apk
# "Signer #1 certificate SHA-256 digest: e73d5afe..." hona chahiye
```

`API_BASE_URL` sirf default hai; phone par Server address se badla ja sakta hai (rebuild ki zaroorat nahi).

## Content operations (operator, standing authorization ke tahat)

Validate → load (draft) → decision record → apply. Example (scenario batch):

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\backend
$env:DEMO_DATABASE_URL = (Get-Content .env.demo | Where-Object { $_ -like 'DATABASE_URL=*' }) -replace '^DATABASE_URL=',''
.\.venv\Scripts\python.exe -m scripts.scenario_content validate --candidates ..\docs\content-review\scenario_batch_A_candidates.json
.\.venv\Scripts\python.exe -m scripts.scenario_content load --candidates ..\docs\content-review\scenario_batch_A_candidates.json --database-url-env DEMO_DATABASE_URL --dry-run
```

Decision ledger mein sirf `scripts\record_owner_decision.py` likhta hai (`--standing-authorization` agent-prepared content ke liye; aapke apne faisle ke liye `--quote`). Uske baad `... apply --database-url-env DEMO_DATABASE_URL --expect-database constitutionx_demo`. Database par koi bhi write karne se pehle backup lo (`docs\content-review\owner-decisions.md` mein tareeka). Kabhi `alembic upgrade head` demo par mat chalao.

---

## I. Final APK aur verification results

**APK:** `C:\Users\Dell\Downloads\ConstitutionX-normal-2026-11-01-4f23cee5.apk`
- SHA-256 `4f23cee5311d655537c88802fb07b880aa582c55fd7e1c770474182299fdafa3`
- `com.constitutionx.app`, version 1.0.0 (1), Android 7.0+ (minSdk 24)
- Profile (local development) build, `APP_ENV=development`; Android debug key, certificate SHA-256 `e73d5afe73824795693d4e4391d75eb926c9e73ddae504850231cfe73f516faf` (POCO par installed app jaisa hi — update par data bana rehta hai). Play Store release **nahi**.
- Source: app code commit `3834a91` (guide/tests ke baad HEAD `895a3dc`, app code same).

**Screenshots (asli app, emulator, 1 Nov):**

![Home](screens/home.png) ![Server address saved](screens/server-dialog-saved.png)
![Profile: Wi-Fi server](screens/profile-server-lan.png) ![Scenario library over Wi-Fi](screens/scenario-library-lan.png)
![Role Play library over Wi-Fi](screens/role-play-library-lan.png) ![Video resume over Wi-Fi](screens/video-resume-lan.png)
![Article reader](screens/article-reader.png) ![Dark mode, 1.5x text](screens/dark-large-text.png)

**Pass / fail / pending:**

| Check | Result | Evidence type |
|---|---|---|
| Scenario list: loading → results (koi "No scenarios yet" flash nahi) | Pass — 5 second ki empty screen reproduce nahi hui; spinner ke baad seedha 53 | Emulator (timed screenshots) |
| Dono list-flow emulator tests | Pass — kaaran harness tha (ek visit mein do search; "1 of 53 shown" ko galat padh raha tha), app nahi | Emulator |
| Written decision: draft, request key aur jawab card hatne par bhi bache; retry same key | Pass | Unit test + emulator |
| Back from Real-life scenarios → Home | Pass (pehle app band ho jata tha) | Emulator |
| Engines harness | Pass — 13/13 + restart 2/2 | Emulator |
| Learn harness (restyle ke baad) | Pass — 32/32 + restart 7/7 | Emulator |
| Wi-Fi: API, login, Learn, scenarios, role play, video (HLS, seek/resume, captions, transcript) bina adb reverse | Pass | Emulator app + LAN API client (laptop) |
| Server links mein 127.0.0.1/localhost nahi (LAN mode) | Pass | LAN API client |
| Naya user: register → login → use → logout → login | Pass (registration: email, password 12–128, display name optional) | LAN API client |
| Do accounts ka isolation (bookmarks, role play session, AI threads/documents, doosre ka ID → 404) | Pass | LAN API client |
| Video tool: add, refusals, idempotency, transcode, poster, publish-guard | Pass; publish success path live data par nahi chalaya (synthetic clip publish nahi ki) | Laptop |
| Dark mode + 1.5x text | Pass (screenshot) | Emulator |
| Backend gate (format, lint, types, 3,587 tests) | Pass | Laptop |
| Flutter gate (format, analyze, 894 tests) | Pass | Laptop |
| **Physical phone par Wi-Fi (USB hata ke)** | **Pending** — POCO connect hone par | — |
| Firewall rules + network Private | **Pending — aapka admin step** (`lan-firewall.ps1`) | — |
| Amendment Acts 15, 72, 75 | Held (source punctuation unsettled) | — |
| App icon / splash abhi Flutter ka default logo | Open polish item | Emulator |
