package bf.sawali.assistance

import android.app.ActivityManager
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.TrafficStats
import android.os.BatteryManager
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import java.net.Inet4Address

/** Caractéristiques et mesures de l'appareil (aucun numéro de série, aucune liste d'applications, aucun nom de compte). */
class Infos(private val c: Context) {
    private var recu = TrafficStats.getTotalRxBytes()
    private var envoye = TrafficStats.getTotalTxBytes()
    private var quand = SystemClock.elapsedRealtime()

    private fun memoire() = ActivityManager.MemoryInfo().also { c.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
    private fun go(o: Long) = Math.round(o / 107374182.4) / 10.0

    fun complet(): JSONObject {
        val m = memoire()
        val disque = StatFs(Environment.getDataDirectory().path)
        val batterie = c.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val niveau = batterie?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val echelle = batterie?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val reseau = JSONArray()
        val cm = c.getSystemService(ConnectivityManager::class.java)
        val actif = cm.activeNetwork
        if (actif != null) {
            val cap = cm.getNetworkCapabilities(actif)
            val nom = when {
                cap?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true -> "Wi-Fi"
                cap?.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) == true -> "Données mobiles"
                cap?.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) == true -> "Câble"
                else -> "Réseau"
            }
            val ip = cm.getLinkProperties(actif)?.linkAddresses?.mapNotNull { (it.address as? Inet4Address)?.hostAddress } ?: emptyList()
            reseau.put(JSONObject().put("nom", nom).put("ipv4", JSONArray(ip)))
        }
        val inventaire = JSONObject()
            .put("systeme", JSONObject().put("nom", "Android").put("version", "${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
                .put("architecture", Build.SUPPORTED_ABIS.firstOrNull()).put("fabricant", Build.MANUFACTURER).put("modele", Build.MODEL))
            .put("processeur", JSONObject().put("nom", Build.HARDWARE).put("coeurs_logiques", Runtime.getRuntime().availableProcessors()))
            .put("memoire", JSONObject().put("totale_go", go(m.totalMem)).put("utilisee_pct", ((m.totalMem - m.availMem) * 100 / m.totalMem).toInt()))
            .put("disques", JSONArray().put(JSONObject().put("lettre", "interne").put("libre_go", go(disque.availableBytes)).put("total_go", go(disque.totalBytes))))
            .put("reseau", reseau)
        if (niveau >= 0) inventaire.put("batterie", JSONObject().put("pct", niveau * 100 / echelle)
            .put("en_charge", (batterie?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0))
        return JSONObject().put("type", "infos_poste").put("android", true).put("machine", "${Build.MANUFACTURER} ${Build.MODEL}")
            .put("utilisateur_session", "").put("session_verrouillee", c.getSystemService(KeyguardManager::class.java).isKeyguardLocked)
            .put("bureau", "").put("capture", "android").put("version_loois", "SAWALI Assistance ${BuildConfig.VERSION_NAME}")
            .put("inventaire", inventaire)
    }

    fun perf(): JSONObject {
        val m = memoire()
        val disque = StatFs(Environment.getDataDirectory().path)
        val maintenant = SystemClock.elapsedRealtime()
        val secondes = ((maintenant - quand) / 1000.0).coerceAtLeast(0.5)
        val r = TrafficStats.getTotalRxBytes(); val e = TrafficStats.getTotalTxBytes()
        val o = JSONObject().put("type", "perf").put("cpu", JSONObject.NULL).put("processus", JSONObject.NULL).put("gourmands", JSONArray())
            .put("memoire_pct", ((m.totalMem - m.availMem) * 100 / m.totalMem).toInt())
            .put("memoire_totale_mo", m.totalMem / 1048576).put("memoire_utilisee_mo", (m.totalMem - m.availMem) / 1048576)
            .put("disque_pct", ((disque.totalBytes - disque.availableBytes) * 100 / disque.totalBytes).toInt())
            .put("disque_libre_go", go(disque.availableBytes))
            .put("reseau_recu_ko", ((r - recu) / 1024 / secondes).toLong()).put("reseau_envoye_ko", ((e - envoye) / 1024 / secondes).toLong())
            .put("demarre_depuis_s", maintenant / 1000)
        recu = r; envoye = e; quand = maintenant
        return o
    }
}
