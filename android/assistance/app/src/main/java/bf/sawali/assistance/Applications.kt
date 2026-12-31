package bf.sawali.assistance

import android.content.Context
import android.content.Intent
import org.json.JSONArray
import org.json.JSONObject

/** Applications qui ont une icône : liste envoyée seulement à la demande, pendant une séance « Contrôler » acceptée. */
object Applications {
    fun liste(c: Context): JSONObject {
        val pm = c.packageManager
        val lancement = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        @Suppress("DEPRECATION") val trouvees = pm.queryIntentActivities(lancement, 0)
        val liste = JSONArray()
        trouvees.map { it.activityInfo.packageName to it.loadLabel(pm).toString() }.distinctBy { it.first }
            .sortedBy { it.second.lowercase() }.take(500).forEach { (paquet, nom) ->
                val version = try { @Suppress("DEPRECATION") pm.getPackageInfo(paquet, 0).versionName } catch (e: Exception) { null }
                liste.put(JSONObject().put("paquet", paquet).put("nom", nom).put("version", version ?: ""))
            }
        return JSONObject().put("type", "applications_liste").put("liste", liste)
    }

    fun ouvrir(c: Context, paquet: String): Boolean {
        val intention = c.packageManager.getLaunchIntentForPackage(paquet) ?: return false
        // Android limite l'ouverture depuis l'arrière-plan : le service d'accessibilité actif y est autorisé
        val contexte: Context = ServiceAcces.instance ?: return false
        return try { contexte.startActivity(intention.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true } catch (e: Exception) { false }
    }
}
