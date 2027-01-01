package bf.sawali.assistance

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.Settings
import android.speech.tts.TextToSpeech
import android.view.Gravity
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp
import java.util.Locale

/**
 * Rappel « le contrôle à distance est désactivé ». Android réserve l'activation à la personne : l'application ne peut que
 * la prévenir, la guider pas à pas et revenir toute seule dès que c'est fait.
 */
object Rappel {
    private const val NOTIF = 5
    private const val CANAL = "rappel"
    /** Écran vers lequel revenir dès que le service s'allume (rempli quand la personne part dans les réglages). */
    @Volatile private var retour: Intent? = null
    @Volatile private var retourJusqua = 0L

    /** Le réglage paraît allumé dans Android, mais le service ne répond pas : il faut l'éteindre puis le rallumer. */
    fun coince(c: Context): Boolean {
        if (ServiceAcces.active()) return false
        val moi = ComponentName(c, ServiceAcces::class.java)
        return Settings.Secure.getString(c.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)
            ?.split(':')?.any { ComponentName.unflattenFromString(it) == moi } == true
    }

    /** Appelé régulièrement par le service d'attente : une notification quand le contrôle s'éteint, puis au plus une par jour. */
    fun verifier(c: Context) {
        val p = c.getSharedPreferences("assistance", Context.MODE_PRIVATE)
        if (ServiceAcces.active()) {
            if (p.contains("rappel_le") || p.contains("eteint_vu")) p.edit().remove("rappel_le").remove("eteint_vu").apply()
            return
        }
        // Au démarrage de l'appareil, Android met quelques secondes à rallumer le service : on attend le tour suivant
        if (!p.getBoolean("eteint_vu", false)) { p.edit().putBoolean("eteint_vu", true).apply(); return }
        if (System.currentTimeMillis() - p.getLong("rappel_le", 0L) < 24 * 3600_000L) return
        p.edit().putLong("rappel_le", System.currentTimeMillis()).apply()
        notifier(c, "Le contrôle à distance est désactivé", "Touchez ici : nous vous guidons pour le remettre.")
    }

    private fun notifier(c: Context, titre: String, texte: String) {
        val g = c.getSystemService(NotificationManager::class.java)
        g.createNotificationChannel(NotificationChannel(CANAL, "Rappels de réglage", NotificationManager.IMPORTANCE_HIGH))
        val toucher = PendingIntent.getActivity(c, 5, Intent(c, AideActivation::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        g.notify(NOTIF, Notification.Builder(c, CANAL).setSmallIcon(R.drawable.notif).setContentTitle(titre).setContentText(texte)
            .setStyle(Notification.BigTextStyle().bigText(texte)).setContentIntent(toucher).build())
    }

    fun effacer(c: Context) = c.getSystemService(NotificationManager::class.java).cancel(NOTIF)

    /** La personne part dans les réglages : la consigne reste sous ses yeux et le retour est préparé (10 minutes). */
    fun attendre(c: Context, ecran: Intent, consigne: String) {
        retour = ecran
        retourJusqua = SystemClock.elapsedRealtime() + 600_000L
        notifier(c, "Allumez « SAWALI Assistance »", consigne)
    }

    /** Le service vient de s'allumer : on efface le rappel et on ramène la personne dans l'application. */
    fun allume(c: Context) {
        effacer(c)
        val i = retour ?: return
        retour = null
        if (SystemClock.elapsedRealtime() < retourJusqua) try { c.startActivity(i) } catch (e: Exception) { }
    }
}

/** Guide en grands caractères pour rallumer le contrôle à distance, avec lecture à voix haute. */
class AideActivation : Activity() {
    private var voix: TextToSpeech? = null
    private var aLire = ""

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        window.statusBarColor = Ui.NUIT
    }

    override fun onResume() {
        super.onResume()
        dessiner()
    }

    override fun onDestroy() {
        voix?.shutdown()
        super.onDestroy()
    }

    private fun dessiner() {
        val page = Ui.colonne(this).apply { setBackgroundColor(Ui.FOND); setPadding(dp(20), dp(24), dp(20), dp(24)) }
        if (ServiceAcces.active()) reussi(page) else guider(page)
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.FOND); isFillViewport = true; fitsSystemWindows = true; addView(page) })
    }

    private fun grand(s: String, taille: Float = 20f, couleur: Int = Ui.TEXTE, gras: Boolean = false) =
        Ui.texte(this, s, taille, couleur, gras).apply { setPadding(0, dp(6), 0, dp(6)) }

    private fun reussi(page: LinearLayout) {
        Rappel.effacer(this)
        page.gravity = Gravity.CENTER
        page.addView(grand("C'est bon !", 32f, Ui.VERT, true).apply { gravity = Gravity.CENTER })
        page.addView(grand("La personne qui vous aide peut maintenant agir sur votre écran, quand vous l'acceptez.").apply { gravity = Gravity.CENTER })
        page.addView(Ui.rangee(this, Ui.picto(this, R.drawable.ic_ok, "Terminer", Ui.VERT) { finish() }))
    }

    private fun etape(page: LinearLayout, numero: Int, texte: String) = page.addView(LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        background = Ui.fond(Color.WHITE, dp(14).toFloat(), Color.parseColor("#E2E8F0"), dp(1))
        setPadding(dp(12), dp(10), dp(12), dp(10))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(10) }
        addView(Ui.texte(context, "$numero", 24f, Color.WHITE, true).apply {
            gravity = Gravity.CENTER
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Ui.NUIT) }
        }, LinearLayout.LayoutParams(dp(48), dp(48)))
        addView(Ui.texte(context, texte, 19f), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(12) })
    })

    private fun guider(page: LinearLayout) {
        val coince = Rappel.coince(this)
        val interrupteur = if (coince) "Éteignez l'interrupteur, puis rallumez-le. Appuyez sur « Autoriser » ou « OK »."
            else "Allumez l'interrupteur. Appuyez sur « Autoriser » ou « OK »."
        val etapes = listOf(
            "Appuyez sur le bouton orange « Ouvrir Les Réglages ».",
            "Cherchez « SAWALI Assistance ». Faites défiler vers le bas ; il peut être rangé dans « Applications installées » ou « Applications téléchargées ».",
            interrupteur,
            "Ne faites rien d'autre : cette application revient toute seule.")
        page.addView(grand("Le contrôle à distance est désactivé", 26f, Ui.NUIT, true))
        page.addView(grand("Suivez ces ${etapes.size} étapes. Si c'est difficile, demandez à un proche de le faire avec vous."))
        etapes.forEachIndexed { i, s -> etape(page, i + 1, s) }
        aLire = "Le contrôle à distance est désactivé. " + etapes.mapIndexed { i, s -> "Étape ${i + 1}. $s" }.joinToString(" ")
        page.addView(Ui.rangee(this,
            Ui.picto(this, R.drawable.ic_controle, "Ouvrir Les Réglages", Ui.ORANGE) { ouvrirReglages(interrupteur) },
            Ui.picto(this, R.drawable.ic_son, "Écouter", Ui.BLEU) { lire() },
            Ui.picto(this, R.drawable.ic_plustard, "Plus Tard", Ui.GRIS) { finish() }))
        // Android 13+ : l'interrupteur peut être gris tant que les « paramètres restreints » ne sont pas autorisés
        if (Build.VERSION.SDK_INT >= 33) {
            page.addView(grand("La ligne est grise et ne répond pas ? Touchez-la une fois, revenez ici, appuyez sur « Fiche Appli », puis en haut sur les trois points ⋮ et « Autoriser les paramètres restreints ».", 16f, Ui.GRIS))
            page.addView(Ui.rangee(this, Ui.picto(this, R.drawable.ic_info, "Fiche Appli", Ui.GRIS) {
                ouvrir(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
            }))
        }
    }

    private fun ouvrirReglages(consigne: String) {
        // Revenir : à la demande d'assistance d'où l'on vient, sinon à cet écran
        val demande = intent.getStringExtra("demande")
        val limite = intent.getLongExtra("limite", 0L)
        val ecran = if (demande != null && SystemClock.elapsedRealtime() < limite)
            Intent(this, Accord::class.java).putExtra("demande", demande).putExtra("limite", limite)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        else Intent(this, AideActivation::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        Rappel.attendre(this, ecran, consigne)
        Toast.makeText(this, "Cherchez « SAWALI Assistance ». $consigne", Toast.LENGTH_LONG).show()
        // Les deux « extras » font surligner la bonne ligne sur beaucoup d'appareils
        val service = ComponentName(this, ServiceAcces::class.java).flattenToString()
        ouvrir(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).putExtra(":settings:fragment_args_key", service)
            .putExtra(":settings:show_fragment_args", Bundle().apply { putString(":settings:fragment_args_key", service) }))
    }

    private fun ouvrir(i: Intent) = try { startActivity(i) }
        catch (e: Exception) { Toast.makeText(this, "Réglage introuvable sur cet appareil.", Toast.LENGTH_LONG).show() }

    private fun lire() {
        val v = voix
        if (v != null) { v.speak(aLire, TextToSpeech.QUEUE_FLUSH, null, "aide"); return }
        voix = TextToSpeech(this) { etat ->
            if (etat == TextToSpeech.SUCCESS) { voix?.language = Locale.FRENCH; voix?.setSpeechRate(0.9f); voix?.speak(aLire, TextToSpeech.QUEUE_FLUSH, null, "aide") }
            else Toast.makeText(this, "La lecture à voix haute n'est pas disponible sur cet appareil.", Toast.LENGTH_LONG).show()
        }
    }
}
