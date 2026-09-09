plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.constitutionx.app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    defaultConfig {
        // Confirmed 2026-09-10. Permanent once the first build reaches Play
        // Console; it cannot be changed after that (REQ-PLAY-002).
        applicationId = "com.constitutionx.app"

        // REQ-PLAY-006: new apps must target Android 16 (API 36), pinned here
        // from the first build rather than inherited.
        targetSdk = 36
        // REQ-PLAY-007: minSdk 24 or higher.
        minSdk = 24

        // REQ-PLAY-009: versionCode increments on every upload.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        release {
            // Debug signing keeps `flutter run --release` working locally.
            // Play App Signing with an upload keystore held OUTSIDE this
            // repository is configured before the first upload
            // (REQ-PLAY-008, REQ-SEC-019). Tracked as a Phase 0 deferral.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

flutter {
    source = "../.."
}
