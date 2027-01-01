package bf.sawali.assistance

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.PowerManager
import android.os.Build
import android.os.IBinder
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/** Service permanent : demande toutes les 5 secondes à SAWALI si un technicien souhaite prendre la main. */
class ServiceVeille : Service() {
    private var minuterie: ScheduledExecutorService? = null
    private var dernierSid = ""
    private var tours = 0
    private var processeur: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        canaux(this)
        val n = Notification.Builder(this, CANAL_VEILLE).setSmallIcon(R.drawable.notif).setContentTitle("SAWALI Assistance")
            .setContentText("Prêt à recevoir une demande d'assistance").setOngoing(true).setContentIntent(ouvrirApplication(this)).build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE) else startForeground(1, n)
        garderEveille(Stockage(this).eveil)
        if (minuterie == null) {
            minuterie = Executors.newSingleThreadScheduledExecutor().also {
                it.scheduleWithFixedDelay({ try { interroger() } catch (e: Exception) { } }, 1, 5, TimeUnit.SECONDS)
            }
        }
        return START_STICKY
    }

    private fun interroger() {
        val stockage = Stockage(this)
        val jeton = stockage.jeton ?: run { stopSelf(); return }
        // Présence de l'application auprès de SAWALI : au démarrage puis toutes les 5 minutes, sans donnée personnelle
        if (tours++ % 60 == 0) {
            Api.appel("/presence-logiciel", JSONObject().put("application", "SAWALI Assistance").put("version", BuildConfig.VERSION_NAME)
                .put("machine", "${Build.MANUFACTURER} ${Build.MODEL}").put("systeme", "Android ${Build.VERSION.RELEASE}"))
        }
        if (ServiceSeance.active) return
        MiseAJour.verifier(this)   // nouvelle version sur ShuyahStore
        Rappel.verifier(this)   // contrôle à distance éteint : la personne est prévenue
        val r = Api.appel("/controle-distance/poste/demande", jeton = jeton)
        if (r.code == 401) { stopSelf(); return }          // retiré ou abonnement inactif : l'écran l'explique à la prochaine ouverture
        val d = r.corps.optJSONObject("demande")
        val gestion = getSystemService(NotificationManager::class.java)
        if (d == null) { if (r.ok) gestion.cancel(2); return }
        if (d.optString("session_id") == dernierSid) return
        dernierSid = d.optString("session_id")
        val accord = Intent(this, Accord::class.java).putExtra("demande", d.toString())
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        val toucher = PendingIntent.getActivity(this, 2, accord, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        gestion.notify(2, Notification.Builder(this, CANAL_DEMANDE).setSmallIcon(R.drawable.notif)
            .setContentTitle("Demande d'assistance à distance")
            .setContentText("${d.optString("technicien")} souhaite ${if (d.optString("mode") == "voir") "voir" else "contrôler"} votre écran. Touchez pour répondre.")
            .setContentIntent(toucher).setAutoCancel(true).setTimeoutAfter(115_000).setCategory(Notification.CATEGORY_CALL).build())
        // Ouverture directe quand Android l'autorise (application visible ou service d'accessibilité actif)
        try { startActivity(accord) } catch (e: Exception) { }
    }

    /** Sans cela, écran éteint, l'appareil s'endort et SAWALI l'affiche « Hors ligne ». */
    private fun garderEveille(oui: Boolean) {
        if (!oui) { relacher(); return }
        if (processeur == null) processeur = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "sawali:veille").apply { setReferenceCounted(false); acquire() }
        @Suppress("DEPRECATION")
        if (wifi == null) wifi = applicationContext.getSystemService(WifiManager::class.java)
            ?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "sawali:veille")?.apply { setReferenceCounted(false); acquire() }
    }

    private fun relacher() {
        processeur?.let { if (it.isHeld) it.release() }; processeur = null
        wifi?.let { if (it.isHeld) it.release() }; wifi = null
    }

    override fun onDestroy() {
        relacher()
        minuterie?.shutdownNow()
        minuterie = null
        super.onDestroy()
    }

    companion object {
        const val CANAL_VEILLE = "veille"
        const val CANAL_DEMANDE = "demande"
        const val CANAL_SEANCE = "seance"

        fun canaux(c: Context) {
            val g = c.getSystemService(NotificationManager::class.java)
            g.createNotificationChannel(NotificationChannel(CANAL_VEILLE, "Attente des demandes", NotificationManager.IMPORTANCE_MIN))
            g.createNotificationChannel(NotificationChannel(CANAL_DEMANDE, "Demandes d'assistance", NotificationManager.IMPORTANCE_HIGH))
            g.createNotificationChannel(NotificationChannel(CANAL_SEANCE, "Séance en cours", NotificationManager.IMPORTANCE_DEFAULT))
        }

        fun ouvrirApplication(c: Context): PendingIntent =
            PendingIntent.getActivity(c, 0, Intent(c, Principal::class.java), PendingIntent.FLAG_IMMUTABLE)

        fun demarrer(c: Context) {
            try { c.startForegroundService(Intent(c, ServiceVeille::class.java)) } catch (e: Exception) { }
        }

        fun arreter(c: Context) { c.stopService(Intent(c, ServiceVeille::class.java)) }
    }
}

/** Reprise de l'attente après un redémarrage ou une mise à jour de l'application. */
class Demarrage : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (Stockage(context).jeton != null) ServiceVeille.demarrer(context)
    }
}
