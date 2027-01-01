// Module « app » de SAWALI Assistance. SIGNATURE : clé PERMANENTE de ShuyahStore lue dans les variables d'environnement (jamais dans le dépôt).
import java.text.SimpleDateFormat
import java.util.Date
import java.util.TimeZone

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Version affichée dans l'application : à augmenter à CHAQUE publication
val versionApp = "1.4.7"
val codeVersion = 20
val dateCompilation: String = SimpleDateFormat("dd/MM/yyyy HH:mm").apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date())

android {
    namespace = "bf.sawali.assistance"
    compileSdk = 34
    defaultConfig {
        applicationId = "bf.sawali.assistance"
        minSdk = 26
        targetSdk = 34
        versionCode = codeVersion
        versionName = versionApp
        // Liaison directe : bibliothèque native gardée pour les téléphones et tablettes (ARM) seulement
        ndk { abiFilters += listOf("armeabi-v7a", "arm64-v8a") }
        buildConfigField("String", "DATE_COMPILATION", "\"$dateCompilation\"")
    }
    val fichierCle = System.getenv("ANDROID_KEYSTORE_FILE")
    signingConfigs {
        if (!fichierCle.isNullOrBlank() && file(fichierCle).exists()) {
            create("shuyahstore") {
                storeFile = file(fichierCle)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
                if (fichierCle.endsWith(".p12", ignoreCase = true)) storeType = "PKCS12"
            }
        }
    }
    buildTypes {
        release { signingConfigs.findByName("shuyahstore")?.let { signingConfig = it } }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { buildConfig = true }
    // La bibliothèque native est compressée dans l'APK : téléchargement plus léger
    packaging { jniLibs { useLegacyPackaging = true } }
}

dependencies {
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("io.getstream:stream-webrtc-android:1.3.10")   // liaison directe (WebRTC) pour les fichiers
    testImplementation("org.json:json:20240303")
    testImplementation("junit:junit:4.13.2")
}
