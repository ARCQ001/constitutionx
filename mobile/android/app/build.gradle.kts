import java.util.Properties

// Release signing (REQ-PLAY-008, REQ-SEC-019): the upload key and its passwords live OUTSIDE
// this repository, in a private key.properties (storeFile, storePassword, keyAlias,
// keyPassword). Its path is CONSTITUTIONX_KEY_PROPERTIES, else
// ~/.constitutionx/signing/key.properties. Without it, release builds fall back to debug
// signing and say so — such a build is never a delivery build.
val releaseKeyProperties: Properties? = run {
    val path = System.getenv("CONSTITUTIONX_KEY_PROPERTIES")
        ?: "${System.getProperty("user.home")}/.constitutionx/signing/key.properties"
    val file = file(path)
    if (file.isFile) Properties().apply { file.inputStream().use { load(it) } } else null
}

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

    signingConfigs {
        if (releaseKeyProperties != null) {
            create("release") {
                storeFile = file(releaseKeyProperties.getProperty("storeFile"))
                storePassword = releaseKeyProperties.getProperty("storePassword")
                keyAlias = releaseKeyProperties.getProperty("keyAlias")
                keyPassword = releaseKeyProperties.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            signingConfig = if (releaseKeyProperties != null) {
                signingConfigs.getByName("release")
            } else {
                logger.warn("ConstitutionX: no release key.properties found; release is DEBUG-signed")
                signingConfigs.getByName("debug")
            }
        }
    }
}

flutter {
    source = "../.."
}
