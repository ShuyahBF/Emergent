package bf.sawali.assistance

import android.content.Context
import android.graphics.Color
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import bf.sawali.assistance.Ui.dp

/** La discussion de la séance en cours, gardée EN MÉMOIRE seulement : rien n'est écrit sur l'appareil ni envoyé ailleurs. */
object Discussion {
    private class Ligne(val moi: Boolean, val texte: String)
    private val lignes = ArrayList<Ligne>()
    /** La fenêtre de discussion ouverte, prévenue à chaque nouveau message (null : fenêtre fermée). */
    @Volatile var ecouteur: (() -> Unit)? = null

    fun ajouter(moi: Boolean, texte: String) {
        synchronized(lignes) {
            lignes.add(Ligne(moi, texte))
            if (lignes.size > 100) lignes.removeAt(0)
        }
        ecouteur?.let { android.os.Handler(android.os.Looper.getMainLooper()).post(it) }
    }

    fun vider() = synchronized(lignes) { lignes.clear() }

    /** Les messages en bulles : les miens à droite en bleu, ceux de la personne qui aide à gauche en gris. */
    fun bulles(c: Context, taille: Float = 19f): LinearLayout = Ui.colonne(c).apply {
        val copie = synchronized(lignes) { ArrayList(lignes) }
        copie.forEach { l ->
            addView(Ui.texte(c, l.texte, taille, if (l.moi) Color.WHITE else Ui.TEXTE).apply {
                background = Ui.fond(if (l.moi) Ui.BLEU else Color.parseColor("#E2E8F0"), c.dp(14).toFloat())
                setPadding(c.dp(12), c.dp(8), c.dp(12), c.dp(8))
            }, LinearLayout.LayoutParams(-2, -2).apply {
                gravity = if (l.moi) Gravity.END else Gravity.START
                topMargin = c.dp(6)
                if (l.moi) marginStart = c.dp(48) else marginEnd = c.dp(48)
            })
        }
    }

    /** Zone qui défile, placée d'emblée sur le dernier message. */
    fun zone(c: Context, taille: Float = 19f): ScrollView = ScrollView(c).apply {
        addView(bulles(c, taille))
        post { fullScroll(View.FOCUS_DOWN) }
    }
}
