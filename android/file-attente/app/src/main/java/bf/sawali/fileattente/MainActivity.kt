package bf.sawali.fileattente

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView

/**
 * File D'Attente : une seule fenêtre, qui affiche l'écran de file d'attente servi par SAWALI
 * (tickets appelés, numéros en attente, actualités en alternance). Sans réseau : un message et « Réessayer ».
 * Au premier lancement, l'application propose de s'ouvrir toute seule à l'allumage de la télé.
 */
class MainActivity : Activity() {
    private lateinit var page: WebView
    private lateinit var panne: LinearLayout
    private val adresse get() = Regles.adresse(BuildConfig.ADRESSE, BuildConfig.VERSION_NAME)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        // L'écran reste allumé toute la journée
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        page = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#0E1F3D"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true                       // l'identité de la télé est gardée ici
            settings.mediaPlaybackRequiresUserGesture = false       // les actualités démarrent seules, sans appui sur la télécommande
            // Pont vers la page : son bouton « Quitter » ferme l'application (la page ne peut rien demander d'autre)
            addJavascriptInterface(object {
                @JavascriptInterface fun quitter() { runOnUiThread { finish() } }
            }, "FileAttenteTele")
            webViewClient = object : WebViewClient() {
                // La fenêtre elle-même ne quitte jamais l'écran de file d'attente ; les actualités, elles, s'affichent DANS la page
                override fun shouldOverrideUrlLoading(vue: WebView, demande: WebResourceRequest) =
                    demande.isForMainFrame && !Regles.permise(demande.url.toString(), BuildConfig.ADRESSE)

                // Page principale injoignable : on le dit, avec « Réessayer »
                override fun onReceivedError(vue: WebView, demande: WebResourceRequest, erreur: WebResourceError) {
                    if (demande.isForMainFrame) montrerPanne(true)
                }
            }
        }

        // Le message de panne, par-dessus la page
        val texte = TextView(this).apply {
            text = "Pas de connexion Internet.\nVérifiez le réseau de la télé, puis réessayez."
            setTextColor(Color.WHITE); textSize = 26f; gravity = Gravity.CENTER
        }
        val essai = Button(this).apply {
            text = "↻  Réessayer"; textSize = 22f
            setOnClickListener { montrerPanne(false); page.loadUrl(adresse) }
        }
        panne = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#0E1F3D")); visibility = View.GONE
            addView(texte)
            addView(essai, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = 48 })
        }
        setContentView(FrameLayout(this).apply { addView(page); addView(panne) })

        if (etat == null) page.loadUrl(adresse) else page.restoreState(etat)
        page.requestFocus()
        if (!Demarrage.demande(this)) proposerDemarrage()
    }

    /** Premier lancement : faut-il ouvrir l'écran tout seul à l'allumage de la télé ? La réponse est gardée ; elle n'est plus redemandée. */
    private fun proposerDemarrage() {
        AlertDialog.Builder(this)
            .setTitle("Ouvrir à l'allumage de la télé ?")
            .setMessage("L'écran de file d'attente peut s'ouvrir tout seul chaque fois que la télé s'allume.")
            .setCancelable(false)
            .setPositiveButton("✓  Oui") { _, _ -> choisirDemarrage(true) }
            .setNegativeButton("✕  Non") { _, _ -> choisirDemarrage(false) }
            .show()
    }

    private fun choisirDemarrage(oui: Boolean) {
        Demarrage.definir(this, oui)
        if (!oui || Regles.demarragePossible(Build.VERSION.SDK_INT, Demarrage.autorise(this))) return
        // Android 10 et suivants : il faut l'autorisation « afficher par-dessus les autres applications » ; on explique, puis on ouvre son réglage
        AlertDialog.Builder(this)
            .setTitle("Une autorisation est nécessaire")
            .setMessage("Sur l'écran qui va s'ouvrir, autorisez « File D'Attente » à s'afficher par-dessus les autres applications, puis revenez avec la touche Retour.")
            .setPositiveButton("➜  Continuer") { _, _ ->
                val ouvert = runCatching { startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))) }.isSuccess
                if (!ouvert) AlertDialog.Builder(this).setMessage("Cette télé ne permet pas l'ouverture automatique. L'écran s'ouvre normalement depuis le lanceur.")
                    .setPositiveButton("✓  Compris", null).show()
            }
            .setNegativeButton("✕  Plus tard", null)
            .show()
    }

    private fun montrerPanne(oui: Boolean) {
        panne.visibility = if (oui) View.VISIBLE else View.GONE
        if (oui) panne.getChildAt(1).requestFocus() else page.requestFocus()
    }

    override fun onSaveInstanceState(etat: Bundle) { super.onSaveInstanceState(etat); page.saveState(etat) }

    /** Télécommande : OK devient Entrée ; Retour ferme l'application (la page n'a rien à fermer). */
    override fun dispatchKeyEvent(evenement: KeyEvent): Boolean {
        if (panne.visibility == View.VISIBLE) return super.dispatchKeyEvent(evenement)
        if (evenement.keyCode == KeyEvent.KEYCODE_BACK) {
            if (evenement.action == KeyEvent.ACTION_UP) finish()
            return true
        }
        val code = Regles.touche(evenement.keyCode)
        return super.dispatchKeyEvent(if (code == evenement.keyCode) evenement else KeyEvent(evenement.downTime, evenement.eventTime, evenement.action, code, evenement.repeatCount, evenement.metaState))
    }
}
