# Signing and builds — status on 2026-10-19

| Build | Certificate SHA-256 | Where | Status |
|---|---|---|---|
| Local development build (profile, `APP_ENV=development`, `http://127.0.0.1:8000`) | `e73d5afe73824795…` (Android debug key) | Installed on the test phone, updated in place since 2026-10-17 | Development only; not distributable |
| Distributable release build (`flutter build apk --release`, `APP_ENV=production`) | `1640f8c7f60ce012f13e70a62c897fc41ee84d506e2729c60632d277474d159d` | Built on this machine, not installed on any device | Signed with the persistent upload key |

**The persistent upload key.** `~/.constitutionx/signing/constitutionx-upload.jks` (alias read from
the private `key.properties`), created 17 Oct 2026, valid until 4 Mar 2054. Its certificate matches
the release APK and the fingerprint recorded on 17 Oct exactly. No key was generated, replaced or
overwritten; no password was printed. The Gradle build signs `release` with it whenever
`key.properties` is present, and debug-signs only if that file is missing (it is present).

**The discrepancy.** On 18–19 Oct I reported the release build as "debug-signed until
`key.properties` is in place". That statement was wrong: I had not checked the build log or the
APK. The build was always signed with the upload key. Nothing about signing changed.

**Consequence for the phone.** The installed development build and the release build have
different certificates, so the release APK cannot be installed over the development build
without uninstalling it (which would erase app data; not done). Testing the release build needs
a separate device or profile, or a planned uninstall — an owner decision.

**Backup.** The keystore backup is **not** recorded as complete. It needs the owner's
confirmation that a copy of the `.jks` and its passwords is stored somewhere other than this
machine.

**Release build contents (inspected 2026-10-19):** no integration-test binding or device-test
code, no test-report markers, no synthetic credentials or fixture filenames, no
`network_security_config` (no cleartext or localhost exception).

## Release-mode validation build beside the development app (assessment, not built)

**Can they coexist?** Yes, if the validation build has its own application ID. Android identifies
an app by its ID; `com.constitutionx.app` (dev build, debug key) and, for example,
`com.constitutionx.app.validation` (release mode, upload key) can be installed side by side, and
neither touches the other's data. Without a separate ID, installing the release-signed build
over the dev build is impossible without uninstalling (certificate mismatch).

**Exact change proposed.** Flutter supports only debug/profile/release modes, so the separation
is a Gradle **product flavor**: a `distribution` dimension with `prod` (no suffix — the real
`com.constitutionx.app`) and `validation` (`applicationIdSuffix = ".validation"`, label
"ConstitutionX (validation)"). Both use the release signing config in release mode. After this,
every build command names its flavor (`--flavor prod` / `--flavor validation`), including CI and
the device-test builds; `prod` output is byte-for-byte the same configuration as today.

**Differences to expect in the validation app:**
- **Sign-in:** separate app storage and keystore entries, so it starts signed out. The synthetic
  account must be signed in on the phone by hand (HyperOS blocks automated typing; synthetic
  credentials are not compiled into any build).
- **Backend and security configuration:** the app accepts `http` only with
  `APP_ENV=development` (REQ-SEC-009), and release mode carries no cleartext exception. A
  validation build against the laptop backend therefore needs either `APP_ENV=development` plus a
  validation-only network-security file allowing `127.0.0.1` (a local configuration that the
  real release must never carry), or an HTTPS backend — which does not exist yet (no hosting).
- **Routing and features:** identical code and routes; only the application ID, label, signing
  and the build-time configuration differ.

**What it would prove:** that release-mode code, R8/obfuscation and the upload-key signature work
on a phone against a local backend. It would **not** prove the hosted release: that needs the real
`com.constitutionx.app` with `APP_ENV=production`, an HTTPS API and the production network
policy — none of which exist until hosting is decided.

**Not done:** no flavor added and no validation build installed; it changes every build command,
so it needs your go-ahead.
