package bf.sawali.assistance

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView

/** Briques d'écran aux couleurs de SAWALI (bleu nuit, bleu électrique). */
object Ui {
    val NUIT = Color.parseColor("#0E1F3D")
    val BLEU = Color.parseColor("#1E90FF")
    val VERT = Color.parseColor("#15803D")
    val ROUGE = Color.parseColor("#BE123C")
    val ORANGE = Color.parseColor("#C2410C")
    val FOND = Color.parseColor("#F1F5F9")
    val TEXTE = Color.parseColor("#0F172A")
    val GRIS = Color.parseColor("#64748B")

    fun Context.dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    fun fond(couleur: Int, rayon: Float, liseré: Int? = null, epaisseur: Int = 0) = GradientDrawable().apply {
        setColor(couleur); cornerRadius = rayon
        if (liseré != null) setStroke(epaisseur, liseré)
    }

    fun colonne(c: Context) = LinearLayout(c).apply { orientation = LinearLayout.VERTICAL }

    fun texte(c: Context, s: String, taille: Float = 14f, couleur: Int = TEXTE, gras: Boolean = false) = TextView(c).apply {
        text = s; textSize = taille; setTextColor(couleur)
        if (gras) typeface = Typeface.DEFAULT_BOLD
        setLineSpacing(0f, 1.15f)
    }

    /**
     * Carte blanche à liseré de couleur, avec titre. `etat` non nul = puce au bout du titre : verte (option active) ou rouge,
     * toujours accompagnée d'un mot (la couleur n'est jamais seule à informer).
     */
    fun carte(c: Context, titre: String, couleur: Int = BLEU, etat: Boolean? = null, mot: String = ""): LinearLayout = colonne(c).apply {
        background = fond(Color.WHITE, c.dp(14).toFloat(), Color.parseColor("#E2E8F0"), c.dp(1))
        setPadding(c.dp(16), c.dp(14), c.dp(16), c.dp(16))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, 0, 0, c.dp(14)) }
        addView(LinearLayout(c).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, c.dp(8))
            addView(texte(c, titre, 16f, couleur, true), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            if (etat != null) {
                val teinte = if (etat) VERT else ROUGE
                addView(View(c).apply { background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(teinte) } },
                    LinearLayout.LayoutParams(c.dp(12), c.dp(12)).apply { setMargins(c.dp(8), 0, c.dp(6), 0) })
                addView(texte(c, mot, 12f, teinte, true))
            }
        })
    }

    fun bouton(c: Context, s: String, couleur: Int = BLEU, action: (View) -> Unit) = Button(c).apply {
        text = s; isAllCaps = false; textSize = 15f; setTextColor(Color.WHITE); typeface = Typeface.DEFAULT_BOLD
        background = fond(couleur, c.dp(10).toFloat()); stateListAnimator = null
        minHeight = c.dp(48); setPadding(c.dp(14), c.dp(10), c.dp(14), c.dp(10))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, c.dp(10), 0, 0) }
        setOnClickListener(action)
    }

    fun champ(c: Context, indication: String, type: Int) = EditText(c).apply {
        hint = indication; inputType = type; textSize = 17f; setTextColor(Color.BLACK); gravity = Gravity.START
        background = fond(Color.parseColor("#F8FAFC"), c.dp(10).toFloat(), Color.parseColor("#CBD5E1"), c.dp(1))
        setPadding(c.dp(12), c.dp(12), c.dp(12), c.dp(12))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, c.dp(6), 0, 0) }
    }
}
