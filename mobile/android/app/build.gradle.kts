plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.constitutionx.constitutionx"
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
        // NOT YET CONFIRMED. The Play application ID is permanent once the first
        // build is uploaded; confirm it before the first closed-test upload
        // (REQ-PLAY-002, section 52.2 Day 6-7).
        applicationId = "com.constitutionx.constitutionx"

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
