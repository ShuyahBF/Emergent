package bf.sawali.assistance

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import kotlin.concurrent.thread

/**
 * Mise à jour de l'application depuis ShuyahStore. Elle est téléchargée et vérifiée toute seule. Android 12 et suivants
 * l'installent sans rien demander ; les versions plus anciennes exigent une confirmation de la personne, proposée par une
 * notification et un grand bouton. Android refuse de toute façon une application signée d'une autre clé.
 */
object MiseAJour {
    private const val MAGASIN = "https://api.shuyahstore.store/api"
    private const val NOTIF = 6
    private const val CANAL = "maj"
    @Volatile private var enCours = false
    /** Version téléchargée qui attend que la personne confirme (0 : rien). */
    @Volatile var enAttente = 0
        private set
    @Volatile private var aLaMain = false     // la personne a touché « Mettre À Jour » : ouvrir la confirmation tout de suite

    /** Regarde au plus toutes les heures ; ne fait jamais rien pendant une séance. */
    fun verifier(c: Context, aLaDemande: Boolean = false, ouverture: Boolean = false) {
        val contexte = c.applicationContext
        val p = contexte.getSharedPreferences("assistance", Context.MODE_PRIVATE)
        val maintenant = System.currentTimeMillis()
        if (enCours || ServiceSeance.active) return
        if (!aLaDemande && maintenant - p.getLong("maj_vue", 0L) < (if (ouverture) 60_000L else 3600_000L)) return   // à l'ouverture : tout de suite
        enCours = true
        aLaMain = aLaDemande
        p.edit().putLong("maj_vue", maintenant).apply()
        thread {
            try { chercher(contexte) }
            catch (e: Exception) { p.edit().remove("maj_vue").apply() }   // pas d'Internet : nouvel essai au prochain tour
            finally { enCours = false }
        }
    }

    private fun lire(adresse: String): HttpURLConnection = (URL(adresse).openConnection() as HttpURLConnection).apply {
        connectTimeout = 20_000; readTimeout = 60_000
    }

    private fun chercher(c: Context) {
        val version = JSONObject(lire("$MAGASIN/apps/${c.packageName}").inputStream.bufferedReader().use { it.readText() })
            .getJSONObject("app").getJSONObject("version_courante")
        val code = version.getInt("version_code")
        if (code <= BuildConfig.VERSION_CODE) { enAttente = 0; effacer(c); return }
        val apk = File(c.cacheDir, "maj-$code.apk")
        val attendu = version.getString("sha256")
        if (!apk.exists() || empreinte(apk) != attendu) {
            c.cacheDir.listFiles { f -> f.name.startsWith("maj-") }?.forEach { it.delete() }
            lire("$MAGASIN/versions/${version.getString("id")}/apk").inputStream.use { e -> apk.outputStream().use { s -> e.copyTo(s) } }
            if (empreinte(apk) != attendu) { apk.delete(); return }
        }
        enAttente = code
        installer(c, apk)
    }

    private fun empreinte(f: File): String {
        val h = MessageDigest.getInstance("SHA-256")
        f.inputStream().use { e -> val t = ByteArray(65536); while (true) { val n = e.read(t); if (n < 0) break; h.update(t, 0, n) } }
        return h.digest().joinToString("") { "%02x".format(it) }
    }

    private fun installer(c: Context, apk: File) {
        val installeur = c.packageManager.packageInstaller
        val reglage = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(c.packageName)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        installeur.mySessions.forEach { try { installeur.abandonSession(it.sessionId) } catch (e: Exception) { } }
        val numero = installeur.createSession(reglage)
        installeur.openSession(numero).use { s ->
            s.openWrite("app", 0, apk.length()).use { sortie -> apk.inputStream().use { it.copyTo(sortie) }; s.fsync(sortie) }
            val drapeaux = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            s.commit(PendingIntent.getBroadcast(c, NOTIF, Intent(c, MiseAJourRecue::class.java), drapeaux).intentSender)
        }
    }

    /** Android demande la confirmation de la personne : tout de suite si elle vient de toucher le bouton, sinon on la prévient. */
    fun confirmer(c: Context, confirmation: Intent) {
        if (aLaMain) {
            aLaMain = false
            try { c.startActivity(confirmation.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return } catch (e: Exception) { }
        }
        val g = c.getSystemService(NotificationManager::class.java)
        g.createNotificationChannel(NotificationChannel(CANAL, "Mises à jour", NotificationManager.IMPORTANCE_HIGH))
        g.notify(NOTIF, Notification.Builder(c, CANAL).setSmallIcon(R.drawable.notif)
            .setContentTitle("Une nouvelle version est prête")
            .setContentText("Touchez ici, puis « Mettre À Jour ».")
            .setContentIntent(ServiceVeille.ouvrirApplication(c)).setAutoCancel(true).build())
    }

    fun effacer(c: Context) = c.getSystemService(NotificationManager::class.java).cancel(NOTIF)
}

/** Réponse d'Android à la demande d'installation. */
class MiseAJourRecue : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, -1) != PackageInstaller.STATUS_PENDING_USER_ACTION) return
        @Suppress("DEPRECATION")
        val confirmation = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
        MiseAJour.confirmer(context, confirmation)
    }
}
