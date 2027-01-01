package bf.sawali.assistance

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Appels à SAWALI (HTTPS seulement). À lancer hors du fil principal. */
object Api {
    const val BASE = "https://api.sawalismartsystems.com/api"
    const val WS = "wss://api.sawalismartsystems.com/api/ws/controle-distance"
    val http: OkHttpClient = OkHttpClient.Builder().connectTimeout(15, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS)
        .pingInterval(20, TimeUnit.SECONDS).build()
    private val JSON = "application/json".toMediaType()

    /** code 0 = pas de réseau. */
    data class Reponse(val code: Int, val corps: JSONObject) {
        val ok get() = code in 200..299
        fun motif(defaut: String): String = when {
            code == 0 -> "Pas de connexion Internet."
            corps.opt("detail") is String -> corps.getString("detail")
            else -> defaut
        }
    }

    fun appel(chemin: String, corps: JSONObject? = null, jeton: String? = null): Reponse = try {
        val r = Request.Builder().url(BASE + chemin)
        if (jeton != null) r.header("X-CaD-Appareil", jeton).header("X-CaD-Version", BuildConfig.VERSION_NAME)   // version affichée dans SAWALI
        if (corps != null) r.post(corps.toString().toRequestBody(JSON))
        http.newCall(r.build()).execute().use { rep ->
            val texte = rep.body?.string().orEmpty()
            Reponse(rep.code, try { JSONObject(texte) } catch (e: Exception) { JSONObject() })
        }
    } catch (e: Exception) { Reponse(0, JSONObject()) }
}
