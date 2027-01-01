package bf.sawali.assistance

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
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

    /**
     * Gros pictogramme rond d'une action, avec une courte légende dessous. Toute la zone est touchable (bien plus de 44 dp)
     * et la légende est lue par les lecteurs d'écran.
     */
    fun picto(c: Context, dessin: Int, legende: String, couleur: Int = BLEU, action: (View) -> Unit) = colonne(c).apply {
        gravity = Gravity.CENTER_HORIZONTAL
        isClickable = true; isFocusable = true; contentDescription = legende
        setPadding(c.dp(4), c.dp(6), c.dp(4), c.dp(6))
        addView(ImageView(c).apply {
            setImageResource(dessin)
            scaleType = ImageView.ScaleType.FIT_CENTER
            setPadding(c.dp(18), c.dp(18), c.dp(18), c.dp(18))
            background = RippleDrawable(ColorStateList.valueOf(Color.parseColor("#55FFFFFF")),
                GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(couleur) }, null)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            isDuplicateParentStateEnabled = true
        }, LinearLayout.LayoutParams(c.dp(72), c.dp(72)))
        addView(texte(c, legende, 12f, NUIT, true).apply { gravity = Gravity.CENTER; setPadding(0, c.dp(6), 0, 0) })
        setOnClickListener(action)
    }

    /** Rangée de pictogrammes, à parts égales. */
    fun rangee(c: Context, vararg pictos: View) = LinearLayout(c).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_HORIZONTAL
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, c.dp(12), 0, 0) }
        for (p in pictos) addView(p, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
    }

    /** Un onglet : son code, son pictogramme, son libellé et, au besoin, un point rouge « à régler ». */
    class Onglet(val code: String, val dessin: Int, val libelle: String, val aRegler: Boolean = false)

    /**
     * Barre d'onglets : l'onglet actif, et lui seul, est en blanc gras sur fond bleu marine avec un petit trait
     * de couleur sous son texte.
     */
    fun onglets(c: Context, liste: List<Onglet>, actif: String, choisir: (String) -> Unit) = LinearLayout(c).apply {
        orientation = LinearLayout.HORIZONTAL
        setBackgroundColor(Color.WHITE)
        setPadding(c.dp(6), c.dp(6), c.dp(6), c.dp(6))
        for (o in liste) {
            val choisi = o.code == actif
            val teinte = if (choisi) Color.WHITE else NUIT
            addView(colonne(c).apply {
                gravity = Gravity.CENTER_HORIZONTAL
                isClickable = true; isFocusable = true; isSelected = choisi
                contentDescription = o.libelle + (if (o.aRegler) ", à régler" else "") + (if (choisi) ", onglet actif" else "")
                if (choisi) background = fond(Color.parseColor("#0A1E3D"), c.dp(10).toFloat())
                setPadding(c.dp(2), c.dp(8), c.dp(2), c.dp(6))
                addView(FrameLayout(c).apply {
                    addView(ImageView(c).apply { setImageResource(o.dessin); setColorFilter(teinte) },
                        FrameLayout.LayoutParams(c.dp(24), c.dp(24), Gravity.CENTER))
                    if (o.aRegler) addView(View(c).apply { background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(ROUGE) } },
                        FrameLayout.LayoutParams(c.dp(10), c.dp(10), Gravity.TOP or Gravity.END))
                }, LinearLayout.LayoutParams(c.dp(34), c.dp(26)))
                addView(texte(c, o.libelle, 11f, teinte, choisi).apply { gravity = Gravity.CENTER; maxLines = 1 })
                addView(View(c).apply { setBackgroundColor(if (choisi) Color.parseColor("#F6A35B") else Color.TRANSPARENT) },
                    LinearLayout.LayoutParams(c.dp(28), c.dp(3)).apply { topMargin = c.dp(3) })
                setOnClickListener { choisir(o.code) }
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }
    }

    fun champ(c: Context, indication: String, type: Int) = EditText(c).apply {
        hint = indication; inputType = type; textSize = 17f; setTextColor(Color.BLACK); gravity = Gravity.START
        background = fond(Color.parseColor("#F8FAFC"), c.dp(10).toFloat(), Color.parseColor("#CBD5E1"), c.dp(1))
        setPadding(c.dp(12), c.dp(12), c.dp(12), c.dp(12))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, c.dp(6), 0, 0) }
    }
}
