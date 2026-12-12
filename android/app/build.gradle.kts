plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// Backend URL for debug builds. Emulator: http://10.0.2.2:8000 (the default).
// Physical phone on the same Wi-Fi: ./gradlew installDebug -PvnucheApiUrl=http://192.168.1.20:8000
val debugApiUrl = (project.findProperty("vnucheApiUrl") as String?) ?: "http://10.0.2.2:8000"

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

        buildConfigField("String", "API_BASE_URL", "\"https://api.vnuche.example\"") // TODO(C1): real backend URL
        buildConfigField("String", "DEV_DEVICE_TOKEN", "\"\"")
        buildConfigField("String", "EMERGENCY_NUMBER", "\"194\"")
    }

    buildTypes {
        debug {
            buildConfigField("String", "API_BASE_URL", "\"$debugApiUrl\"")
            // Accepted only by the backend's in-memory demo patient (no DATABASE_URL).
            buildConfigField("String", "DEV_DEVICE_TOKEN", "\"dev-token-baba-vera\"")
            // Debug builds NEVER dial the real emergency number.
            buildConfigField("String", "EMERGENCY_NUMBER", "\"\"")
        }
        release {
            isMinifyEnabled = false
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
    debugImplementation(libs.androidx.ui.tooling)
}
