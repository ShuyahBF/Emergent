package bf.sawali.assistance

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Context
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Display
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.LinearLayout
import android.graphics.drawable.GradientDrawable
import android.widget.ImageView
import bf.sawali.assistance.Ui.dp

/** Gestes et saisie à la place de la personne. N'agit que sur appel d'une séance acceptée en mode « Contrôler ». */
class ServiceAcces : AccessibilityService() {
    private val h = Handler(Looper.getMainLooper())
    private var bandeau: View? = null
    private var secret = StringBuilder()      // texte tapé dans un champ mot de passe (Android ne le relit pas)
    private var champSecret: AccessibilityNodeInfo? = null
    var surFocus: ((Boolean) -> Unit)? = null

    override fun onServiceConnected() { instance = this; Rappel.allume(this) }
    override fun onInterrupt() {}
    override fun onUnbind(intent: android.content.Intent?): Boolean { instance = null; return super.onUnbind(intent) }
    override fun onDestroy() { instance = null; super.onDestroy() }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        val ecouteur = surFocus ?: return
        ecouteur(event.source?.isEditable == true)
    }

    private fun tailleEcran(): Point {
        val p = Point()
        @Suppress("DEPRECATION") getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(p)
        return p
    }

    /** Geste le long d'une suite de points (un seul point = toucher ; durée longue = appui long). */
    fun geste(points: List<Pair<Float, Float>>, dureeMs: Long) {
        if (points.isEmpty()) return
        val t = tailleEcran()
        fun x(v: Float) = v.coerceIn(0f, t.x - 1f)
        fun y(v: Float) = v.coerceIn(0f, t.y - 1f)
        val chemin = Path()
        chemin.moveTo(x(points[0].first), y(points[0].second))
        for (p in points.drop(1)) chemin.lineTo(x(p.first), y(p.second))
        h.post {
            dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(chemin, 0, dureeMs.coerceIn(1, 5000))).build(), null, null)
        }
    }

    fun action(nom: String): Boolean {
        val code = when (nom) {
            "retour" -> GLOBAL_ACTION_BACK
            "accueil" -> GLOBAL_ACTION_HOME
            "recents" -> GLOBAL_ACTION_RECENTS
            "notifications" -> GLOBAL_ACTION_NOTIFICATIONS
            "verrouiller" -> if (Build.VERSION.SDK_INT >= 28) GLOBAL_ACTION_LOCK_SCREEN else return false
            else -> return false
        }
        return performGlobalAction(code)
    }

    private fun champActif(): AccessibilityNodeInfo? = findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.takeIf { it.isEditable }

    /** Insère du texte à la position du curseur, ou efface (`effacer` = nombre de caractères avant le curseur). */
    fun saisir(texte: String, effacer: Int = 0) = h.post {
        val n = champActif() ?: return@post
        var nouveau: String
        var position: Int
        if (n.isPassword) {
            if (champSecret != n) { champSecret = n; secret = StringBuilder() }
            secret.setLength((secret.length - effacer).coerceAtLeast(0))
            secret.append(texte)
            nouveau = secret.toString(); position = nouveau.length
        } else {
            val actuel = if (n.isShowingHintText) "" else n.text?.toString().orEmpty()
            var debut = n.textSelectionStart.let { if (it < 0) actuel.length else it.coerceAtMost(actuel.length) }
            val fin = n.textSelectionEnd.let { if (it < 0) debut else it.coerceIn(debut, actuel.length) }
            if (debut == fin) debut = (debut - effacer).coerceAtLeast(0)
            nouveau = actuel.substring(0, debut) + texte + actuel.substring(fin)
            position = debut + texte.length
        }
        n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, nouveau) })
        n.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, position)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, position)
        })
    }

    fun entree() = h.post {
        val n = champActif() ?: return@post
        if (Build.VERSION.SDK_INT >= 30) n.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id) else saisir("\n")
    }

    /** Bandeau rouge « {technicien} voit votre écran » avec « Arrêter » (fenêtre d'accessibilité : aucune autorisation de superposition). */
    fun montrerBandeau(texte: String, arreter: () -> Unit) = h.post {
        masquerMaintenant()
        val c: Context = this
        val ligne = LinearLayout(c).apply {
            gravity = Gravity.CENTER_VERTICAL
            background = Ui.fond(Ui.ROUGE, dp(24).toFloat())
            setPadding(dp(14), dp(4), dp(4), dp(4))
            addView(Ui.texte(c, "● $texte", 12f, Color.WHITE, true))
            // Gros pictogramme « arrêt » : un seul geste pour couper la séance
            addView(ImageView(c).apply {
                setImageResource(R.drawable.ic_arret)
                contentDescription = "Arrêter la séance"
                setPadding(dp(8), dp(8), dp(8), dp(8))
                background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Ui.NUIT) }
                setOnClickListener { arreter() }
            }, LinearLayout.LayoutParams(dp(46), dp(46)).apply { setMargins(dp(10), 0, 0, 0) })
        }
        val p = WindowManager.LayoutParams(-2, -2, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT).apply { gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL; y = dp(64) }
        try { getSystemService(WindowManager::class.java).addView(ligne, p); bandeau = ligne } catch (e: Exception) { }
    }

    private fun masquerMaintenant() {
        bandeau?.let { try { getSystemService(WindowManager::class.java).removeView(it) } catch (e: Exception) { } }
        bandeau = null
    }

    fun masquerBandeau() = h.post { masquerMaintenant(); secret = StringBuilder(); champSecret = null }

    companion object {
        @Volatile var instance: ServiceAcces? = null
            private set
        fun active() = instance != null
    }
}
