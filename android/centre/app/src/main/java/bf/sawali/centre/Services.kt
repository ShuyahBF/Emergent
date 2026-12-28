package bf.sawali.centre

import android.os.Build
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

// ===== Deux appels en arrière-plan, jamais bloquants : présence auprès de SAWALI et dernière version publiée =====
object Services {
    private val demarreLe = Instant.now().toString()

    private fun <T> appel(adresse: String, faire: (HttpURLConnection) -> T): T? = runCatching {
        val c = URL(adresse).openConnection() as HttpURLConnection
        try { c.connectTimeout = 20_000; c.readTimeout = 20_000; faire(c) } finally { c.disconnect() }
    }.getOrNull()

    /** Signal de présence (aucune donnée personnelle) : application, version, modèle du téléphone. */
    fun presence() {
        appel("https://api.sawalismartsystems.com/api/presence-logiciel") { c ->
            c.requestMethod = "POST"; c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            val corps = JSONObject().put("application", "Centre Android").put("version", BuildConfig.VERSION_NAME)
                .put("deploye_le", BuildConfig.DATE_COMPILATION).put("machine", "${Build.MANUFACTURER} ${Build.MODEL}")
                .put("systeme", "Android ${Build.VERSION.RELEASE}").put("demarre_le", demarreLe)
            c.outputStream.use { it.write(corps.toString().toByteArray()) }
            c.responseCode
        }
    }

    /** Numéro de version publié dans ShuyahStore ; 0 si inconnu. */
    fun versionPubliee(): Int = appel("https://api.shuyahstore.store/api/apps/${BuildConfig.APPLICATION_ID}") { c ->
        val o = JSONObject(c.inputStream.use { String(it.readBytes()) })
        (o.optJSONObject("app") ?: o).optJSONObject("version_courante")?.optInt("version_code") ?: 0
    } ?: 0
}
