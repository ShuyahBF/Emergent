package bf.sawali.centre

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import java.io.File

// ===== Le Centre de formations dans un navigateur intégré. La connexion (compte Centre, code WhatsApp) se fait sur le Centre =====

class Principal : Activity() {
    private val minuterie = Handler(Looper.getMainLooper())
    private var choixFichier: ValueCallback<Array<Uri>>? = null
    private lateinit var majBouton: Button

    /** Présence au démarrage puis toutes les 5 minutes. */
    private val signal = object : Runnable {
        override fun run() { Thread { Services.presence() }.start(); minuterie.postDelayed(this, 300_000) }
    }
    private lateinit var page: WebView
    private lateinit var attente: ProgressBar
    private lateinit var racine: FrameLayout
    private lateinit var erreur: TextView
    private var pleinEcran: View? = null
    private var finPleinEcran: WebChromeClient.CustomViewCallback? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val d = resources.displayMetrics.density
        racine = FrameLayout(this)
        val colonne = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; fitsSystemWindows = true; setBackgroundColor(Color.rgb(10, 30, 61)) }

        // Barre du haut : revenir, actualiser, fermer (pictogramme et légende)
        val barre = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL; setPadding((8 * d).toInt(), (4 * d).toInt(), (8 * d).toInt(), (4 * d).toInt()) }
        fun bouton(texte: String, action: () -> Unit) = Button(this, null, android.R.attr.borderlessButtonStyle).apply {
            text = texte; setTextColor(Color.WHITE); isAllCaps = false; setOnClickListener { action() }
        }
        barre.addView(bouton("← Retour") { reculer() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        barre.addView(bouton("⟳ Actualiser") {
            Toast.makeText(this, "Actualisation en cours…", Toast.LENGTH_SHORT).show(); erreur.visibility = View.GONE; page.reload()
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        barre.addView(bouton("✕ Fermer") { finish() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        colonne.addView(barre, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))

        majBouton = bouton("⬇ Nouvelle version : actualiser maintenant") {
            runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://shuyahstore.store/app/${BuildConfig.APPLICATION_ID}"))) }
        }.apply { setBackgroundColor(Color.rgb(30, 144, 255)); visibility = View.GONE }
        colonne.addView(majBouton, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))

        attente = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal)
        colonne.addView(attente, LinearLayout.LayoutParams(MATCH_PARENT, (4 * d).toInt()))

        page = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true                 // la session du Centre y est gardée
            settings.allowFileAccess = false
            addJavascriptInterface(Pont(), "CentreAndroid")   // seules les pages SAWALI s'affichent dans cette fenêtre
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (resteDansLeCentre(request.url.toString())) return false
                    runCatching { startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                        .onFailure { Toast.makeText(this@Principal, "Aucune application ne peut ouvrir ce lien", Toast.LENGTH_LONG).show() }
                    return true
                }
                override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                    if (request.isForMainFrame) erreur.visibility = View.VISIBLE
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView, pourcent: Int) {
                    attente.progress = pourcent
                    attente.visibility = if (pourcent < 100) View.VISIBLE else View.INVISIBLE
                }
                // Vidéo en plein écran
                override fun onShowCustomView(view: View, callback: CustomViewCallback) {
                    pleinEcran = view; finPleinEcran = callback
                    view.setBackgroundColor(Color.BLACK)
                    racine.addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
                }
                override fun onHideCustomView() { quitterPleinEcran() }
                // Envoi d'un fichier depuis une page du Centre
                override fun onShowFileChooser(view: WebView, retour: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                    choixFichier?.onReceiveValue(null)
                    choixFichier = retour
                    return runCatching { startActivityForResult(params.createIntent(), 1); true }.getOrElse { choixFichier = null; false }
                }
            }
        }
        val zone = FrameLayout(this)
        zone.addView(page, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        erreur = TextView(this).apply {
            text = "Le Centre est injoignable.\nVérifiez votre connexion Internet puis touchez « Actualiser »."
            gravity = Gravity.CENTER; setTextColor(Color.BLACK); setBackgroundColor(Color.WHITE); textSize = 16f; visibility = View.GONE
        }
        zone.addView(erreur, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        colonne.addView(zone, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        racine.addView(colonne)
        setContentView(racine)

        if (savedInstanceState == null || page.restoreState(savedInstanceState) == null) page.loadUrl(ADRESSE_CENTRE)
    }

    @Deprecated("Retour du choix de fichier")
    override fun onActivityResult(requete: Int, resultat: Int, donnees: Intent?) {
        if (requete != 1) return
        choixFichier?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultat, donnees))
        choixFichier = null
    }

    override fun onStart() {
        super.onStart()
        signal.run()
        Thread {
            if (Services.versionPubliee() > BuildConfig.VERSION_CODE) runOnUiThread { majBouton.visibility = View.VISIBLE }
        }.start()
    }

    override fun onStop() { minuterie.removeCallbacks(signal); super.onStop() }

    /** Enregistre un PDF reçu de la page (attestation) dans « Téléchargements ». */
    inner class Pont {
        @JavascriptInterface
        fun enregistrerPdf(base64: String, nom: String) {
            val reussi = runCatching {
                val octets = Base64.decode(base64, Base64.DEFAULT)
                if (Build.VERSION.SDK_INT >= 29) {
                    val v = ContentValues().apply {
                        put(MediaStore.Downloads.DISPLAY_NAME, nomSur(nom))
                        put(MediaStore.Downloads.MIME_TYPE, "application/pdf")
                        put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                    }
                    val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v)!!
                    contentResolver.openOutputStream(uri)!!.use { it.write(octets) }
                } else File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), nomSur(nom)).writeBytes(octets)
            }.isSuccess
            runOnUiThread {
                Toast.makeText(this@Principal, if (reussi) "✓ PDF enregistré dans Téléchargements" else "Enregistrement du PDF impossible", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun quitterPleinEcran() {
        pleinEcran?.let { racine.removeView(it) }
        pleinEcran = null
        finPleinEcran?.onCustomViewHidden()
        finPleinEcran = null
    }

    private fun reculer() {
        when {
            pleinEcran != null -> quitterPleinEcran()
            page.canGoBack() -> page.goBack()
            else -> finish()
        }
    }

    @Deprecated("Geste « retour » du téléphone")
    override fun onBackPressed() = reculer()

    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); page.saveState(outState) }

    override fun onPause() { page.onPause(); super.onPause() }          // le son s'arrête quand on quitte la page
    override fun onResume() { super.onResume(); page.onResume() }
    override fun onDestroy() { page.destroy(); super.onDestroy() }

}
