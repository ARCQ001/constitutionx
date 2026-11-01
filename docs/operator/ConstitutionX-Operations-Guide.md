# ConstitutionX — Operations Guide (Hinglish)

Version: 2 Nov 2026. Yeh guide isliye hai ki aap **Claude ke bina** app chala sako — laptop restart ho, Claude ki usage limit khatam ho, naya phone add karna ho, ya naya video daalna ho. Har command is project mein chala kar dekhi gayi hai; jo step abhi physical phone par check nahi hua, uske saath **(phone par pending)** likha hai.

> **Operator** = aap, laptop par. **User** = jo phone par app chalata hai.
> Is guide mein koi password, API key, token ya test credential nahi hai.

---

## A. Quick start — laptop restart ke baad

**Folder aur terminal:** Windows **PowerShell** (Start → "PowerShell" likho → Windows PowerShell). Administrator ki zaroorat nahi.

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30
powershell -ExecutionPolicy Bypass -File .\start-demo.ps1 -Lan
```

**Sahi output aisa dikhta hai** (2 Nov ko is laptop par chala kar copy kiya):

```
Wi-Fi mode: Wi-Fi on 'Airtel_brij_7349' (Public), laptop address 192.168.1.23
1/7 WSL (Redis)
   Redis service active
2/7 Chroma on 127.0.0.1:8001 (private)
3/7 Demo backend on 0.0.0.0:8000 (no migration)
4/7 Media server on 0.0.0.0:8002 (signed video only)
5/7 Background worker (video transcoding, documents)
6/7 Waiting for the backend to be ready
   backend ready (database, cache and vector store up)
7/7 Same-Wi-Fi check
   the API answers at http://192.168.1.23:8000 (200)

   ==============================================================
   Phone server address:  http://192.168.1.23:8000
   ...
```

1. **Phone ka server URL:** box mein `Phone server address: http://192.168.x.x:8000` — yahi phone mein daalna hai (section C). IP aapke Wi-Fi ke hisaab se badalta hai.
2. **Sab healthy hai ya nahi:**

```powershell
powershell -ExecutionPolicy Bypass -File .\health-demo.ps1
```

Aisa dikhna chahiye (2 Nov, tested):

```
PostgreSQL (1986)    : Running | listening on ::, 0.0.0.0
Redis (WSL)          : active; keepalive running
Chroma (8001)        : listening on 127.0.0.1
Backend (8000)       : listening on 0.0.0.0
Media server (8002)  : listening on 0.0.0.0
Worker               : running
Readiness            : ready (cache up, database up, vector_store up)
Wi-Fi address        : http://192.168.1.23:8000 (Wi-Fi, network profile Public)
Firewall rules       : 0 of 2 (lan-firewall.ps1)
```

"Firewall rules 2 of 2" tab hoga jab aap section C ka ek-baar wala admin step kar loge.

3. **Band karna (data safe):** `powershell -ExecutionPolicy Bypass -File .\stop-demo.ps1` — sirf ConstitutionX ke processes band hote hain; PostgreSQL chalta rehta hai; account, progress, bookmarks, XP sab database mein safe.
4. **Restart:** `stop-demo.ps1`, phir `start-demo.ps1 -Lan`. Launcher dobara chalana safe hai — jo service chal rahi hai use chhod deta hai ("already listening … left as it is"). Launcher **kabhi migration nahi chalata** aur data/quota reset nahi karta.
5. **USB fallback (purana tareeka, POCO cable se):** `start-demo.ps1` bina `-Lan` — backend sirf 127.0.0.1 par, phone `adb reverse` se.

### Service aur port table

| Service | Port / jagah | Kaun start karta hai | Network par khula? |
|---|---|---|---|
| PostgreSQL 18 (`postgresql-x64-18`) | 1986 | Windows service (Automatic) | Nahi — koi firewall rule nahi |
| Redis | WSL `Ubuntu-24.04` ke andar | launcher (WSL keepalive + `redis-server`) | Nahi |
| Chroma (vector store) | 127.0.0.1:8001 | launcher | Nahi (sirf laptop) |
| ConstitutionX API | 8000 | launcher | `-Lan` mode mein: sirf Private network + local subnet (firewall rule) |
| Media server (video) | 8002 | launcher | `-Lan` mode mein: sirf signed, expire hone wale video links |
| Worker (video transcoding, documents) | — | launcher | — |

---

## B. Manual fallback — launcher fail ho to har service haath se

Order: **PostgreSQL → WSL/Redis → Chroma → Backend → Media server → Worker**. Har service ki **alag PowerShell window** kholo aur khuli rakho — **logs usi window mein dikhte hain** (error wahi padho).

```powershell
# 0. PostgreSQL (Windows service) — chal raha hai?
Get-Service postgresql-x64-18          # Status: Running hona chahiye
Start-Service postgresql-x64-18        # band ho to (admin PowerShell)

cd C:\Users\Dell\OneDrive\Desktop\SEP_30\backend

# 1. Window 1 — WSL ko jagaye rakho (band mat karo)
wsl -d Ubuntu-24.04 -e sleep infinity
# 2. Redis (kisi bhi window se)
wsl -d Ubuntu-24.04 -e systemctl is-active redis-server         # "active"
wsl -d Ubuntu-24.04 -u root -e systemctl start redis-server     # agar inactive
# 3. Window 2 — Chroma
.\.venv\Scripts\chroma.exe run --path data/chroma --host 127.0.0.1 --port 8001
# 4. Window 3 — Backend (Wi-Fi mode; USB mode ke liye --host 127.0.0.1)
$env:CX_LAN_MEDIA_BASE_URL = "http://<laptop-ip>:8002"
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
# 5. Window 4 — Media server
$env:CX_LAN_MEDIA_BASE_URL = "http://<laptop-ip>:8002"
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m scripts.local_media_server --host 0.0.0.0 --port 8002
# 6. Window 5 — Worker
.\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m app.workers.run
```

`<laptop-ip>` = `ipconfig` mein Wi-Fi adapter ka IPv4 address. `CX_LAN_MEDIA_BASE_URL` set na ho to video links phone par nahi khulenge.

**Health check (haath se):** browser ya PowerShell: `http://127.0.0.1:8000/api/v1/health/ready` → `"status":"ready"`, aur cache, database, vector_store sab `up`. `http://127.0.0.1:8000/api/v1/health/live` → 200.

**Configuration:** `backend\.env.demo` (kabhi share mat karo). Isme sirf yeh variables hain (naam, value nahi):
`APP_ENV, DATABASE_URL, DEMO_DATABASE_URL, REDIS_URL, JWT_SECRET, IDENTIFIER_HASH_SECRET, GEMINI_API_KEY, GEMINI_MODEL, MEDIA_STORAGE_PROVIDER, MEDIA_LOCAL_ROOT, MEDIA_CDN_BASE_URL, MEDIA_SIGNING_KEY, MEDIA_SIGNED_URL_TTL_SECONDS, FFMPEG_PATH, FFPROBE_PATH, RATE_LIMIT_ENABLED, AI_TEACHER_ENABLED, AI_DOCUMENTS_ENABLED, SCENARIO_AI_ENABLED, ROLE_PLAY_CUSTOM_DECISIONS_ENABLED`. Wi-Fi mode mein launcher `CX_LAN_MEDIA_BASE_URL` khud set karta hai.

---

## C. Same Wi-Fi setup (bina USB)

### C1. Ek baar ka admin step (operator)

1. **Sirf bharose wale network ko Private banao** (ghar ka Wi-Fi ya apna hotspot). College/office/public Wi-Fi ko Private **mat** banao. Settings → Network & internet → Wi-Fi → network ka naam → **Network profile type: Private**.
2. **Administrator PowerShell** (Start → PowerShell par right-click → Run as administrator):

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30
powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1
```

Yeh kya karta hai:
- Do rules banata hai: **TCP 8000** (API) aur **TCP 8002** (video) — sirf **Private** profile aur **local subnet** ke liye. Firewall on rehta hai; router par koi port forwarding nahi; PostgreSQL, Redis, Chroma kabhi nahi khulte.
- Purana rule **"ConstitutionX backend (dev)"** (TCP 8000, har network, koi bhi address — zaroorat se zyada khula) **disable** karta hai (delete nahi). Wapas chahiye to: `Enable-NetFirewallRule -DisplayName 'ConstitutionX backend (dev)'`
- Laptop par do purane **`python.exe`** rules hain jo **Public** network par har port allow karte hain (kisi purane "Allow access" prompt se). Script inhe **nahi chhedta**, sirf batata hai. Inhe band karna optional hai — asar: is laptop ke har Python program par Public network par incoming connection band. Karna ho to: `powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1 -DisablePythonPublicRules`. Wapas: Windows Defender Firewall → Advanced settings → Inbound Rules → `python.exe` → Enable Rule.
- Rules hatane ho to: `... .\lan-firewall.ps1 -Remove`.

**Check (admin nahi chahiye):** `powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1 -Status` — network profile, ConstitutionX rules aur Public `python.exe` rules ki ginti dikhata hai.

### C2. Phone par (user)

Sign in screen ke neeche (ya sign-in ke baad **Profile**) → **Server: … Change** → laptop ka address (jaise `http://192.168.1.23:8000`) → **Test connection** → "Server answered" dikhe to **Save** → app ko recent apps se hata kar dobara kholo. APK dobara banane ki zaroorat **nahi**. (phone par pending — emulator par tested)

Server address ke rules: plain `http://` sirf private network (192.168.x.x, 10.x.x.x, 172.16–31.x.x) ya laptop-loopback ke liye maana jata hai.

### C3. Router / network / IP badal jaye

1. Laptop par `start-demo.ps1 -Lan` dobara (ya `health-demo.ps1`) → naya address "Phone server address" / "Wi-Fi address" line mein.
2. Launcher bole "listening on 127.0.0.1 only (USB mode)" → `stop-demo.ps1`, phir `start-demo.ps1 -Lan`.
3. Phone: Server → Change → naya address → Test → Save → app band karke kholo.
4. Naya network bhi bharose ka ho to Private banao (C1 step 1). Firewall rules dobara banane ki zaroorat nahi.

### C4. Zaroori baatein

- **Laptop chalta rehna chahiye** (sleep/band = phone ko server nahi milega). Laptop ka power setting "sleep: never (plugged in)" rakho.
- **Internet kis cheez ke liye:** AI Teacher, Summarize with AI, scenario analysis aur Role Play ke written decisions — laptop par internet (Gemini). Baaki sab (Learn, Acts, quizzes, videos, predefined Role Play) sirf same Wi-Fi par chalta hai.
- Learn ka offline copy (Constitution → **Save**) server ke bina bhi padha ja sakta hai.
- Yeh **local hosting** hai — internet par public deployment nahi.

### C5. Troubleshooting (Wi-Fi)

| Problem | Check | Fix |
|---|---|---|
| Test connection fail | `health-demo.ps1`: Backend 0.0.0.0? "reachable on that address"? | `start-demo.ps1 -Lan` |
| Laptop par chalta hai, phone par nahi | Network Private? `lan-firewall.ps1 -Status` mein 2 rules? Dono same Wi-Fi par? | C1 karo. Guest/college Wi-Fi aksar devices ko aapas mein baat nahi karne deta (**client isolation**) — phone ka hotspot on karo aur laptop ko usse jodo |
| App khulta hai par video nahi chalta | Launcher `-Lan` se chala? Media server 0.0.0.0:8002? | `stop-demo.ps1` → `start-demo.ps1 -Lan` (video links laptop ke Wi-Fi IP se bante hain; link expire ho to app khud naya maangta hai) |
| Purana IP | Phone mein server address purana | C3 |

---

## D. Doosra Android phone aur naya user

**Kaun sa APK:** `C:\Users\Dell\Downloads\ConstitutionX-normal-2026-11-02-<hash>.apk` (section I mein exact naam + SHA-256). Ise USB/Drive se phone par bhejo — sirf apne bharose ke tareeke se.

1. Android **7.0 ya naya** chahiye.
2. Phone par file kholo → "Install unknown apps" → us app (Files/Chrome) ke liye **Allow from this source** → **Install**.
3. Yeh **local development build** hai (profile mode, Android debug key) — Play Store release nahi.
4. **Update:** naya APK upar se install karo (same signing key → account aur saved data bana rehta hai). **Uninstall mat karo** — uninstall se phone ka saved data mit jata hai. POCO par USB se: `& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" -s 49MVGYPN5PVSSK8P install -r <apk>`.
5. Server set karo (C2).

**Naya account:** Sign in → **Create account** → Email, Password (12–128 characters), Display name (optional) → account ban jata hai aur seedha andar. **Email verification aur "forgot password" is project mein nahi hain** — password yaad rakho. Doosre account ka data kabhi nahi dikhta (tested).

**Pehla use:** Home → Explore se module chuno: Articles, Learn, Quizzes, Videos, AI Teacher, Real-life scenarios, Role Play, Profile. Home ke search box se seedha Constitution search.

---

## E. Naya video add karna — Claude ke bina

**Files kahan rakhein:** `C:\Users\Dell\OneDrive\Desktop\SEP_30\docs\local-video-input\` (yeh folder Git mein nahi jata). Saath mein captions **WebVTT** (`.vtt`) aur optional transcript JSON. Examples: `docs\operator\video-sample\sample.en.vtt`, `sample.transcript.json`, aur is batch ke asli captions `docs\operator\video-batch-2026-11-02\captions\`.

Captions nahi hain to — free, local transcription (internet sirf pehli baar model download ke liye):

```powershell
python -m venv C:\cx-whisper; C:\cx-whisper\Scripts\python -m pip install faster-whisper numpy
C:\cx-whisper\Scripts\python docs\operator\video-batch-2026-11-02\transcribe.py docs\local-video-input C:\cx-transcripts medium "Article 21"
```

Machine transcript ko **khud padh kar sahi karo** (spelling, Article number), timing video ke andar ho — tabhi captions banao. Bina check kiye captions publish mat karo.

**Commands** (`backend` folder, launcher chal raha ho):

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\backend
$RUN = ".\.venv\Scripts\python.exe -I scripts\run_with_demo_env.py .\.venv\Scripts\python.exe -m scripts.video_ingest"

# 1. Check (kuch save nahi hota)
Invoke-Expression "$RUN add --file ..\docs\local-video-input\video.mp4 --title 'Article 21: ...' --description '...' --topic fundamental-rights --language hi --articles 21 --source-authority '...' --source-document '...' --licence-note '...' --captions C:\cx-captions\video.hi.vtt --transcript C:\cx-captions\video.transcript.json --dry-run"
# 2. Same command bina --dry-run → "video <id>" milega, transcoding queue
# 3. Status
Invoke-Expression "$RUN status"                 # sab videos
Invoke-Expression "$RUN status --id <video-id>" # "processing ready" ka intezaar
# 4. Poster (optional)
Invoke-Expression "$RUN poster --id <video-id> --file C:\cx-captions\poster.jpg"
# 5. Khud dekho (video, captions, transcript), phir publish — aapka faisla:
Invoke-Expression "$RUN publish --id <video-id> --reviewer <aapka-app-email> --confirm"
```

- Same file dobara add karne par kuch duplicate nahi banta ("already added; nothing added").
- **Fail hua job:** `status` mein `processing failed` → worker window ka error padho → `Invoke-Expression "$RUN retry --id <video-id>"` (ready video ko nahi chhedta, adhoora package pehle hatata hai).
- **Phone par check:** Videos → video → play, seek, captions on/off, transcript, back jao aur dobara kholo (resume).
- `--standing-authorization` sirf agent ke account (`content-agent@constitutionx.test`) ke liye hai — aapka email us flag ke saath refuse hota hai.

---

## F. Manual app-check checklist

Har step ke saath expected result. ✔ = is build par emulator par check hua; 📱 = physical phone par pending.

**F1. Learn**
1. Learn → Read the Constitution → Part III → Article 21 → official text, SOURCE, EXPLANATION alag dikhte hain. ✔
2. Home ke search box → "21" → Article 21 pehle, 21A baad mein. ✔
3. Article 21 par bookmark icon → Learn → Bookmarks mein dikhta hai. ✔
4. Constitution → **Save** → "N Articles saved on this device" → Wi-Fi band karo → Article khulta hai, "You are offline … (edition …)". ✔
5. App band karke kholo → Article wahi scroll position par. ✔

**F2. Summarize with AI**
1. Article 21 → neeche **AI SUMMARY** → language (English / हिन्दी / Hinglish) → **Summarize with AI** → kuch second mein summary, label "AI-generated summary — not the official text". ✔
2. Back jao, dobara kholo → summary bina naye request ke dikhti hai; doosre user ke liye server ki cache se turant ("saved earlier"). ✔
3. Article 31 (omitted) → "Status from the official source — nothing was generated". ✔ (API)
4. Laptop ka internet band → "AI summaries are unavailable right now… official text above is complete" + Try again. ✔ (widget test)
5. Phone offline → "You're offline, so a summary can't be generated". ✔ (widget test)

**F3. Real-life scenarios**
1. Home → Real-life scenarios → list (53) → koi case → situation likho → Analyse → result, citations (Article numbers). ✔
2. Facts kam hon → app "missing fact" sawal poochta hai; jawab do → result update. ✔

**F4. Role Play**
1. Role Play → scenario → option chuno → outcome card + sources. ✔
2. "Write your own decision" → likho → verdict. ✔
3. Beech mein app band karo → dobara kholo → wahi step se resume. ✔
4. Last step → SUMMARY card (score, XP). ✔

**F5. Videos**
1. Videos → koi Article video → play → seek (slider) → captions on → transcript. ✔ (emulator, LAN)
2. Back jao → dobara kholo → "Resume from …". ✔

**F6. Accounts**
1. Naya account banao → sign out → sign in → data bana hai. ✔ (API)
2. Doosra account → pehle account ke bookmarks/sessions nahi dikhte. ✔ (API)

Physical phone par poora F1–F6 abhi **pending** 📱.

---

## G. Troubleshooting aur recovery

| Symptom | Check | Fix |
|---|---|---|
| Readiness: **cache down** (Redis/WSL ruk gaya) | `wsl -d Ubuntu-24.04 -e systemctl is-active redis-server` | `start-demo.ps1 -Lan` (WSL keepalive + Redis dobara) |
| **Port occupied** (8000/8001/8002) | `Get-NetTCPConnection -State Listen -LocalPort 8000` → `OwningProcess` | `stop-demo.ps1`; kisi aur program ka ho to use band karo |
| **Purana IP** | Phone ka server address ≠ `health-demo.ps1` ka Wi-Fi address | C3 |
| **Backend unavailable** | `health-demo.ps1` → Backend/Readiness line | Backend window ka error padho; `stop-demo.ps1` → `start-demo.ps1 -Lan` |
| **Worker failure** / video "processing" mein atka | `health-demo.ps1` → Worker; `video_ingest status` | `start-demo.ps1` (worker start); job failed ho to `video_ingest retry --id` |
| **Gemini quota** khatam / AI "unavailable" ya "limit reached" | Laptop par internet? | Quota roz reset hota hai (Pacific midnight ≈ 12:30–1:30 PM IST). Bypass ya reset mat karo. Learn, Acts, videos, predefined Role Play chalte rehte hain |
| **Laptop restart** | — | Section A. Worker adhoore jobs khud uthata hai |
| "Session expired" | — | Dobara sign in (data safe) |
| Too many requests (429) | Rate limit | Thoda ruko |

**Claude ki usage limit ≠ Gemini API quota:**
- **Claude** sirf coding assistant hai jisne app banaya. Uski limit khatam hone se **app par koi asar nahi** — launcher, app, video tool sab Claude ke bina chalte hain.
- **Gemini API quota** app ke andar ke live AI features (AI Teacher, Summarize with AI, scenario analysis, written decisions) ki daily limit hai. Khatam ho to sirf yeh features "limit reached / unavailable" dikhate hain; baaki app chalta hai.
- **Backend failure** mein `health-demo.ps1` batata hai kaunsi service down hai.

---

## H. Naya APK banana (operator)

```powershell
cd C:\Users\Dell\OneDrive\Desktop\SEP_30\mobile
flutter build apk --profile --dart-define=API_BASE_URL=http://127.0.0.1:8000 --dart-define=APP_ENV=development
# output: mobile\build\app\outputs\flutter-apk\app-profile.apk
& "$env:LOCALAPPDATA\Android\Sdk\build-tools\36.0.0\apksigner.bat" verify --print-certs build\app\outputs\flutter-apk\app-profile.apk
# "Signer #1 certificate SHA-256 digest: e73d5afe73824795693d4e4391d75eb926c9e73ddae504850231cfe73f516faf" hona chahiye
Get-FileHash build\app\outputs\flutter-apk\app-profile.apk -Algorithm SHA256
```

`API_BASE_URL` sirf default hai; phone par Server setting se badalta hai.

---

## I. Is release ki details aur results

(Neeche ka hissa release ke saath bhara gaya.)
