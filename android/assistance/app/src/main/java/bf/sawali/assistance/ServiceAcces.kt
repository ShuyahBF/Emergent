package bf.sawali.assistance

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Context
import android.content.Intent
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
import kotlin.math.abs
import android.view.ViewConfiguration
import android.view.MotionEvent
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

    // Place et forme du bandeau (écart au centre, hauteur depuis le bas), gardées sur l'appareil d'une séance à l'autre
    private val place by lazy { getSharedPreferences("assistance", Context.MODE_PRIVATE) }
    private var decalageX: Int
        get() = place.getInt("bandeau_x", 0)
        set(v) = place.edit().putInt("bandeau_x", v).apply()
    private var decalageY: Int
        get() = place.getInt("bandeau_y", -1)
        set(v) = place.edit().putInt("bandeau_y", v).apply()
    private var reduit: Boolean
        get() = place.getBoolean("bandeau_reduit", false)
        set(v) = place.edit().putBoolean("bandeau_reduit", v).apply()

    /**
     * Bandeau rouge « {technicien} voit votre écran » avec « Arrêter » (fenêtre d'accessibilité : aucune autorisation de
     * superposition). On le DÉPLACE avec le doigt, et on le RÉDUIT en un rond rouge qui reste toujours visible, pour ne
     * rien masquer (clavier d'un code ou d'un mot de passe).
     */
    fun montrerBandeau(texte: String, arreter: () -> Unit): Boolean = h.post {
        masquerMaintenant()
        val c: Context = this
        if (decalageY < 0) decalageY = dp(64)
        fun redessiner() { montrerBandeau(texte, arreter) }
        fun picto(dessin: Int, description: String, fond: Int, action: () -> Unit) = ImageView(c).apply {
            setImageResource(dessin)
            contentDescription = description
            setPadding(dp(10), dp(10), dp(10), dp(10))
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(fond) }
            setOnClickListener { action() }
        }
        val ligne = LinearLayout(c).apply { gravity = Gravity.CENTER_VERTICAL }
        if (reduit) {
            // Rond rouge avec un œil : « on voit votre écran ». Un toucher le rouvre.
            ligne.addView(picto(R.drawable.ic_voir, "$texte. Toucher pour agrandir.", Ui.ROUGE) { reduit = false; redessiner() },
                LinearLayout.LayoutParams(dp(52), dp(52)))
        } else {
            ligne.background = Ui.fond(Ui.ROUGE, dp(28).toFloat())
            ligne.setPadding(dp(12), dp(4), dp(4), dp(4))
            ligne.addView(ImageView(c).apply { setImageResource(R.drawable.ic_deplacer) }, LinearLayout.LayoutParams(dp(20), dp(20)))
            ligne.addView(Ui.texte(c, texte, 12f, Color.WHITE, true).apply { maxWidth = dp(140); setPadding(dp(8), 0, 0, 0) })
            ligne.addView(picto(R.drawable.ic_discussion, "Ouvrir la discussion", Ui.VERT) { ouvrirDiscussion() },
                LinearLayout.LayoutParams(dp(46), dp(46)).apply { marginStart = dp(8) })
            ligne.addView(picto(R.drawable.ic_reduire, "Réduire le bandeau", Ui.BLEU) { reduit = true; redessiner() },
                LinearLayout.LayoutParams(dp(46), dp(46)).apply { marginStart = dp(8) })
            ligne.addView(picto(R.drawable.ic_arret, "Arrêter la séance", Ui.NUIT) { arreter() },
                LinearLayout.LayoutParams(dp(46), dp(46)).apply { marginStart = dp(8) })
        }
        val p = WindowManager.LayoutParams(-2, -2, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT).apply {
            gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            // La place gardée reste dans l'écran, même si l'appareil a été tourné entre-temps
            val ecran = tailleEcran()
            x = decalageX.coerceIn(-ecran.x / 3, ecran.x / 3)
            y = decalageY.coerceIn(0, maxOf(0, ecran.y - dp(120)))
        }
        rendreDeplacable(ligne, p)
        // En mode réduit, le rond lui-même sert à déplacer ; un simple toucher l'agrandit
        if (reduit) rendreDeplacable(ligne.getChildAt(0), p, ligne)
        try { getSystemService(WindowManager::class.java).addView(ligne, p); bandeau = ligne } catch (e: Exception) { }
    }

    /** Glisser pour déplacer ; sans mouvement, le toucher reste un clic. Le bandeau ne sort jamais de l'écran. */
    private fun rendreDeplacable(poignee: View, p: WindowManager.LayoutParams, fenetre: View = poignee) {
        var departX = 0f
        var departY = 0f
        var origineX = 0
        var origineY = 0
        var deplace = false
        val seuil = ViewConfiguration.get(this).scaledTouchSlop
        poignee.setOnTouchListener { v, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> { departX = e.rawX; departY = e.rawY; origineX = p.x; origineY = p.y; deplace = false }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - departX
                    val dy = e.rawY - departY
                    if (deplace || abs(dx) > seuil || abs(dy) > seuil) {
                        deplace = true
                        val t = tailleEcran()
                        val marge = maxOf(0, (t.x - fenetre.width) / 2)
                        p.x = (origineX + dx.toInt()).coerceIn(-marge, marge)
                        p.y = (origineY - dy.toInt()).coerceIn(0, maxOf(0, t.y - fenetre.height - dp(48)))
                        decalageX = p.x; decalageY = p.y
                        try { getSystemService(WindowManager::class.java).updateViewLayout(fenetre, p) } catch (ex: Exception) { }
                    }
                }
                MotionEvent.ACTION_UP -> if (!deplace) v.performClick()
            }
            true
        }
    }

    private var carteMessage: View? = null

    /**
     * Message de la personne qui aide, affiché EN GRAND par-dessus tout (écran verrouillé compris) : une notification seule
     * passe inaperçue. Trois réponses d'un seul geste ; rien n'est gardé.
     */
    fun montrerMessage(de: String, texte: String, repondre: (String) -> Unit): Boolean = h.post {
        masquerMessage()
        val c: Context = this
        val carte = Ui.colonne(c).apply {
            background = Ui.fond(Color.WHITE, dp(18).toFloat(), Ui.BLEU, dp(3))
            setPadding(dp(18), dp(14), dp(18), dp(14))
            addView(Ui.texte(c, "Discussion avec $de", 16f, Ui.NUIT, true))
            // Toute la discussion de la séance, le dernier message en bas ; hauteur limitée, le reste défile
            addView(Discussion.zone(c, 20f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6); bottomMargin = dp(12) })
            limiter(getChildAt(childCount - 1), tailleEcran().y * 2 / 5)
            addView(LinearLayout(c).apply {
                listOf("Oui" to Ui.VERT, "Non" to Ui.ROUGE, "J'ai lu" to Ui.BLEU, "Écrire" to Ui.ORANGE).forEach { (mot, couleur) ->
                    addView(Ui.texte(c, mot, 20f, Color.WHITE, true).apply {
                        gravity = Gravity.CENTER
                        background = Ui.fond(couleur, dp(14).toFloat())
                        minHeight = dp(56)
                        setOnClickListener {
                            masquerMessage()
                            if (mot != "Écrire") { repondre(mot); Reponse.effacer(c) }
                            // Réponse libre : fenêtre de saisie (la carte, elle, ne peut pas recevoir le clavier)
                            else ouvrirDiscussion()
                        }
                    }, LinearLayout.LayoutParams(0, dp(56), 1f).apply { setMargins(dp(4), 0, dp(4), 0) })
                }
            })
        }
        val largeur = minOf(tailleEcran().x - dp(32), dp(460))
        val p = WindowManager.LayoutParams(largeur, -2, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT).apply { gravity = Gravity.CENTER }
        try { getSystemService(WindowManager::class.java).addView(carte, p); carteMessage = carte } catch (e: Exception) { }
    }

    /** Ramène la hauteur d'une zone au maximum voulu, une fois sa taille connue. */
    private fun limiter(v: View, maximum: Int) = v.viewTreeObserver.addOnGlobalLayoutListener {
        if (v.height > maximum) { v.layoutParams.height = maximum; v.requestLayout() }
    }

    fun ouvrirDiscussion() {
        masquerMessage()
        startActivity(Intent(this, Ecrire::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun masquerMessage() {
        carteMessage?.let { try { getSystemService(WindowManager::class.java).removeView(it) } catch (e: Exception) { } }
        carteMessage = null
    }

    private fun masquerMaintenant() {
        bandeau?.let { try { getSystemService(WindowManager::class.java).removeView(it) } catch (e: Exception) { } }
        bandeau = null
    }

    fun masquerBandeau() = h.post { masquerMessage(); masquerMaintenant(); secret = StringBuilder(); champSecret = null }

    companion object {
        @Volatile var instance: ServiceAcces? = null
            private set
        fun active() = instance != null
    }
}
