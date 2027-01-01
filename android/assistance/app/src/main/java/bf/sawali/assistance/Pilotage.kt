package bf.sawali.assistance

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.ProgressBar
import android.view.View
import android.view.Gravity
import android.graphics.Color
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import java.io.File
import java.io.OutputStream
import java.util.concurrent.ConcurrentHashMap

/**
 * Console de pilotage de SAWALI dans l'application : mêmes fonctions que dans le navigateur.
 * Seul le site officiel peut y être affiché (le pont d'enregistrement de fichiers lui est donc réservé).
 */
class Pilotage : Activity() {
    private lateinit var web: WebView
    private var choix: ValueCallback<Array<Uri>>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Ui.NUIT
        web = WebView(this)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.allowFileAccess = false
        web.settings.allowContentAccess = false
        web.addJavascriptInterface(Enregistreur(), "SawaliAndroid")
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (officiel(request.url)) return false
                if (request.isForMainFrame) try { startActivity(Intent(Intent.ACTION_VIEW, request.url)) } catch (e: Exception) { }
                return request.isForMainFrame
            }
        }
        // Jauge circulaire et « Patientez… » tant que la page n'est pas là : jamais d'écran vide sans explication
        val attente = Ui.colonne(this).apply {
            gravity = Gravity.CENTER
            addView(ProgressBar(context))
            addView(Ui.texte(context, "Patientez…", 14f, Color.WHITE, true).apply { gravity = Gravity.CENTER })
        }
        web.setBackgroundColor(Color.TRANSPARENT)
        web.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView, progres: Int) { if (progres >= 80) attente.visibility = View.GONE }

            override fun onShowFileChooser(view: WebView, retour: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                choix?.onReceiveValue(null)
                choix = retour
                return try { startActivityForResult(params.createIntent().putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 1); true }
                catch (e: Exception) { choix = null; false }
            }
        }
        setContentView(FrameLayout(this).apply { fitsSystemWindows = true; setBackgroundColor(Ui.NUIT); addView(attente); addView(web) })
        if (etat == null || web.restoreState(etat) == null) web.loadUrl(SITE + (intent.getStringExtra("chemin") ?: "/piloter"))
    }

    private fun officiel(u: Uri) = u.scheme == "https" && (u.host == "sawalismartsystems.com" || u.host == "www.sawalismartsystems.com")

    override fun onActivityResult(code: Int, resultat: Int, data: Intent?) {
        if (code != 1) return
        val liste = data?.clipData?.let { c -> Array(c.itemCount) { c.getItemAt(it).uri } } ?: data?.data?.let { arrayOf(it) }
        choix?.onReceiveValue(if (resultat == RESULT_OK) liste else null)
        choix = null
    }

    override fun onSaveInstanceState(etat: Bundle) { super.onSaveInstanceState(etat); web.saveState(etat) }

    @Deprecated("Retour = page précédente, puis fermeture")
    override fun onBackPressed() { if (web.canGoBack()) web.goBack() else finish() }

    override fun onDestroy() { web.destroy(); super.onDestroy() }

    /** Fichiers récupérés sur le poste piloté : Téléchargements › « SAWALI Assistance ». */
    private inner class Enregistreur {
        private val flux = ConcurrentHashMap<String, Pair<String, OutputStream>>()
        private var suivant = 0

        @JavascriptInterface
        fun debut(nom: String): String = try {
            val propre = Logique.nomSur(nom)
            val sortie: OutputStream = if (Build.VERSION.SDK_INT >= 29) {
                val v = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, propre)
                    put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/SAWALI Assistance")
                }
                contentResolver.openOutputStream(contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v)!!)!!
            } else {
                File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), propre).outputStream()
            }
            val id = "f${++suivant}"
            flux[id] = Pair(propre, sortie)
            id
        } catch (e: Exception) { annoncer("Enregistrement impossible sur cet appareil."); "" }

        @JavascriptInterface
        fun morceau(id: String, base64: String) {
            try { flux[id]?.second?.write(Base64.decode(base64, Base64.DEFAULT)) } catch (e: Exception) { flux.remove(id); annoncer("Enregistrement interrompu.") }
        }

        @JavascriptInterface
        fun fin(id: String) {
            val f = flux.remove(id) ?: return
            try { f.second.close(); annoncer("Enregistré dans Téléchargements : ${f.first}") } catch (e: Exception) { annoncer("Enregistrement interrompu.") }
        }

        private fun annoncer(s: String) = runOnUiThread { Toast.makeText(this@Pilotage, s, Toast.LENGTH_LONG).show() }
    }

    companion object { const val SITE = "https://sawalismartsystems.com" }
}
