package bf.sawali.assistance

import android.app.Activity
import android.app.NotificationManager
import android.content.Intent
import android.media.RingtoneManager
import android.media.projection.MediaProjectionConfig
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.os.CountDownTimer
import android.os.SystemClock
import android.view.Gravity
import android.view.WindowManager
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp
import org.json.JSONObject
import kotlin.concurrent.thread

/** Fenêtre d'accord : Autoriser, Voir seulement ou Refuser. Sans réponse en 110 secondes, c'est un refus. */
class Accord : Activity() {
    private var sid = ""
    private var mode = "controler"
    private var technicien = ""
    private var choisi = "controler"
    private var repondu = false
    private var minuterie: CountDownTimer? = null
    private var limite = 0L                 // fin du délai de réponse (horloge de l'appareil)
    private var controleAffiche = false     // état du contrôle tactile quand la fenêtre a été dessinée

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        val d = try { JSONObject(intent.getStringExtra("demande") ?: "{}") } catch (e: Exception) { JSONObject() }
        sid = d.optString("session_id")
        if (sid.isEmpty()) { finish(); return }
        mode = d.optString("mode", "controler")
        technicien = d.optString("technicien")
        // Le délai ne repart pas à zéro quand la fenêtre est redessinée ou rouverte après l'activation du contrôle
        limite = intent.getLongExtra("limite", SystemClock.elapsedRealtime() + 110_000)
        intent.putExtra("limite", limite)
        if (SystemClock.elapsedRealtime() >= limite) {
            Toast.makeText(this, "La demande a expiré : demandez à la personne de la relancer.", Toast.LENGTH_LONG).show()
            startActivity(Intent(this, AideActivation::class.java))
            finish(); return
        }
        controleAffiche = ServiceAcces.active()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // La demande allume l'écran, même verrouillé : la personne doit la voir (elle reste libre de refuser)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        getSystemService(NotificationManager::class.java).cancel(2)
        window.statusBarColor = Ui.NUIT

        val page = Ui.colonne(this).apply { setBackgroundColor(Ui.NUIT); setPadding(dp(20), dp(28), dp(20), dp(24)); gravity = Gravity.CENTER_VERTICAL }
        val decompte = Ui.texte(this, "", 13f, android.graphics.Color.parseColor("#FCD34D"), true)
        page.addView(Ui.carte(this, "🖥️ Demande d'assistance", Ui.ROUGE).apply {
            addView(Ui.texte(context, d.optString("technicien", "Support SAWALI"), 20f, Ui.NUIT, true))
            addView(Ui.texte(context, if (mode == "voir") "souhaite VOIR votre écran." else "souhaite VOIR et CONTRÔLER votre écran.", 15f))
            val motif = d.optString("motif").takeIf { it.isNotBlank() && it != "null" }
            if (motif != null) addView(Ui.texte(context, "Motif : $motif", 14f, Ui.NUIT))
            addView(Ui.texte(context, "Demande ${d.optString("numero")}" + if (d.optBoolean("enregistree")) " · la séance est enregistrée" else "", 12f, Ui.GRIS))
            addView(Ui.texte(context, "N'acceptez que si vous avez vous-même demandé de l'aide. Fermez vos applications bancaires et de paiement.", 13f, Ui.ORANGE, true))
            if (mode != "voir" && !ServiceAcces.active()) {
                addView(Ui.texte(context, "Le contrôle à distance est désactivé : la personne pourra seulement regarder.", 18f, Ui.ORANGE, true))
                addView(Ui.rangee(context, Ui.picto(context, R.drawable.ic_controle, "Activer Le Contrôle", Ui.ORANGE) {
                    startActivity(Intent(this@Accord, AideActivation::class.java).putExtra("demande", intent.getStringExtra("demande")).putExtra("limite", limite))
                }))
            }
            val choix = mutableListOf<android.view.View>()
            if (mode != "voir" && ServiceAcces.active())
                choix.add(Ui.picto(context, R.drawable.ic_controle, "Autoriser Le Contrôle", Ui.VERT) { accepter("controler") })
            choix.add(Ui.picto(context, R.drawable.ic_voir, "Voir Seulement") { accepter("voir") })
            choix.add(Ui.picto(context, R.drawable.ic_fermer, "Refuser", Ui.ROUGE) { refuser() })
            addView(Ui.rangee(context, *choix.toTypedArray()))
        })
        page.addView(decompte)
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.NUIT); isFillViewport = true; fitsSystemWindows = true; addView(page) })
        if (etat == null) try { RingtoneManager.getRingtone(this, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION))?.play() } catch (e: Exception) { }
        minuterie?.cancel()
        minuterie = object : CountDownTimer((limite - SystemClock.elapsedRealtime()).coerceIn(1000L, 110_000L), 1000) {
            override fun onTick(reste: Long) { decompte.text = "Sans réponse, la demande sera refusée dans ${reste / 1000} s." }
            override fun onFinish() { refuser() }
        }.start()
    }

    /** Retour du guide : le bouton « Autoriser Le Contrôle » apparaît si le service vient d'être allumé. */
    override fun onResume() {
        super.onResume()
        if (sid.isNotEmpty() && !isFinishing && controleAffiche != ServiceAcces.active()) recreate()
    }

    private fun accepter(m: String) {
        choisi = m
        val g = getSystemService(MediaProjectionManager::class.java)
        // Android 14 : tout l'écran, jamais « une seule application » (le technicien doit voir ce que voit la personne)
        val demande = if (Build.VERSION.SDK_INT >= 34) g.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
            else g.createScreenCaptureIntent()
        startActivityForResult(demande, 1)
    }

    override fun onActivityResult(code: Int, resultat: Int, data: Intent?) {
        if (code != 1) return
        if (resultat != RESULT_OK || data == null) { Toast.makeText(this, "Partage d'écran refusé.", Toast.LENGTH_LONG).show(); refuser(); return }
        repondu = true
        minuterie?.cancel()
        startForegroundService(Intent(this, ServiceSeance::class.java).putExtra("sid", sid).putExtra("mode", choisi)
            .putExtra("resultat", resultat).putExtra("donnees", data).putExtra("technicien", technicien))
        finish()
    }

    private fun refuser() {
        if (repondu) return
        repondu = true
        minuterie?.cancel()
        val jeton = Stockage(this).jeton
        val cible = sid
        thread { Api.appel("/controle-distance/poste/sessions/$cible/reponse", JSONObject().put("accepte", false), jeton) }
        finish()
    }

    @Deprecated("Retour = refus")
    override fun onBackPressed() = refuser()

    override fun onDestroy() {
        minuterie?.cancel()
        super.onDestroy()
    }
}
