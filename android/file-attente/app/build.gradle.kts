// Configuration de « File D'Attente » (télé de salle d'attente) : identifiant, version et signature. Aucune bibliothèque : une fenêtre web suffit.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "bf.sawali.fileattente"
    compileSdk = 35

    defaultConfig {
        applicationId = "bf.sawali.fileattente"
        // Android 5.0 au minimum : les premières télés Android TV
        minSdk = 21
        targetSdk = 35
        // versionCode : +1 à chaque APK livré
        versionCode = 1
        versionName = "1.0.0"
        // L'écran de file d'attente, servi par SAWALI : l'application reste à jour sans réinstallation
        buildConfigField("String", "ADRESSE", "\"https://api.sawalismartsystems.com/api/file-attente/tv\"")
    }

    // Signature avec la clé PERMANENTE de ShuyahStore, lue dans des variables d'environnement (aucune clé dans le dépôt).
    fun secret(nom: String): String? = System.getenv(nom)?.takeIf { it.isNotBlank() }
    val cle = secret("ANDROID_KEYSTORE_FILE")?.takeIf { file(it).exists() }
    if (cle != null) {
        signingConfigs.create("release") {
            storeFile = file(cle)
            storePassword = secret("ANDROID_KEYSTORE_PASSWORD")
            keyAlias = secret("ANDROID_KEY_ALIAS")
            keyPassword = secret("ANDROID_KEY_PASSWORD")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            if (cle != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    buildFeatures { buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    // Tests des règles pures (adresses permises, touches de la télécommande)
    testImplementation("junit:junit:4.13.2")
}
