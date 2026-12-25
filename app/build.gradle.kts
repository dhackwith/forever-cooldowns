import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Phones only take an update signed with the key of the version they have. Without KEYSTORE_FILE, this PC's debug key signs.
val keystore: String? = System.getenv("KEYSTORE_FILE")?.takeIf { it.isNotBlank() }

android {
    namespace = "app.foreverarmoury.cooldowns"
    compileSdk = 36

    defaultConfig {
        applicationId = "app.foreverarmoury.cooldowns"
        minSdk = 26
        targetSdk = 36
        // raise it for each release: tools/release.py publishes it, and phones are told of it
        versionCode = System.getenv("COOLDOWNS_VERSION")?.toIntOrNull() ?: 4
        versionName = "1.0.$versionCode"
    }

    signingConfigs {
        if (keystore != null) {
            create("own") {
                storeFile = file(keystore)
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = "cooldowns"
                keyPassword = System.getenv("KEYSTORE_PASSWORD")
            }
        }
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystore != null) "own" else "debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
