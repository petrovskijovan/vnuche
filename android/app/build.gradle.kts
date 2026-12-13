plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// Backend URL for debug builds. Emulator: http://10.0.2.2:8000 (the default).
// Physical phone on the same Wi-Fi: ./gradlew installDebug -PvnucheApiUrl=http://192.168.1.20:8000
val debugApiUrl = (project.findProperty("vnucheApiUrl") as String?) ?: "http://10.0.2.2:8000"

// Demo APK for judges: ./gradlew assembleDemo -PvnucheDemoApiUrl=https://<public backend>
// It uses the demo patient's token, skips pairing and never dials 194.
val demoApiUrl = (project.findProperty("vnucheDemoApiUrl") as String?) ?: ""

android {
    namespace = "mk.vnuche"
    compileSdk {
        version = release(37) { minorApiLevel = 1 } // Compose 2026.12 needs API 37.1
    }

    defaultConfig {
        applicationId = "mk.vnuche"
        minSdk = 29 // Android 10: needed for CallScreeningService (task B17)
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        buildConfigField("String", "API_BASE_URL", "\"https://api.vnuche.example\"") // TODO(C1): real backend URL
        buildConfigField("String", "DEV_DEVICE_TOKEN", "\"\"")
        buildConfigField("String", "EMERGENCY_NUMBER", "\"194\"")
        // Demo only: who gets an SMS when her blood pressure spikes. Empty = no SMS.
        buildConfigField("String", "DEMO_ALERT_SMS", "\"\"")
    }

    buildTypes {
        debug {
            buildConfigField("String", "API_BASE_URL", "\"$debugApiUrl\"")
            // Accepted only by the backend's in-memory demo patient (no DATABASE_URL).
            buildConfigField("String", "DEV_DEVICE_TOKEN", "\"dev-token-baba-vera\"")
            // Debug builds NEVER dial the real emergency number.
            buildConfigField("String", "EMERGENCY_NUMBER", "\"\"")
            buildConfigField("String", "DEMO_ALERT_SMS", "\"078296085\"")
        }
        release {
            isMinifyEnabled = false
        }
        create("demo") {
            initWith(getByName("release"))
            applicationIdSuffix = ".demo" // installs next to a debug build
            versionNameSuffix = "-demo"
            signingConfig = signingConfigs.getByName("debug") // sideloadable, not for a store
            buildConfigField("String", "API_BASE_URL", "\"$demoApiUrl\"")
            buildConfigField("String", "DEV_DEVICE_TOKEN", "\"dev-token-baba-vera\"")
            // The demo build NEVER dials the real emergency number.
            buildConfigField("String", "EMERGENCY_NUMBER", "\"\"")
            buildConfigField("String", "DEMO_ALERT_SMS", "\"078296085\"")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

// Fail early instead of shipping a demo APK that points nowhere.
tasks.matching { it.name == "preDemoBuild" }.configureEach {
    doFirst {
        require(demoApiUrl.isNotBlank()) { "Set -PvnucheDemoApiUrl=https://... for the demo build" }
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.androidx.work.runtime.ktx)
    debugImplementation(libs.androidx.ui.tooling)
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.rules)
    androidTestImplementation(libs.androidx.test.ext.junit)
}
