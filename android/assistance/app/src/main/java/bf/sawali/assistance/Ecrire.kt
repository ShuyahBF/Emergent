package bf.sawali.assistance

import android.app.Activity
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp

/** La discussion de la séance : tous les messages, et une zone pour écrire. Rien n'est gardé après la séance. */
class Ecrire : Activity() {
    private var actualiser: () -> Unit = {}

    override fun onResume() {
        super.onResume()
        Discussion.ecouteur = actualiser
        actualiser()
    }

    override fun onPause() {
        Discussion.ecouteur = null
        super.onPause()
    }

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        if (!ServiceSeance.active) { finish(); return }
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        window.statusBarColor = Ui.NUIT
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE or WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)

        val saisie = EditText(this).apply {
            hint = "Écrivez votre réponse ici"
            textSize = 22f
            minLines = 3
            gravity = Gravity.TOP
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI     // en paysage, le clavier ne recouvre pas tout l'écran
            background = Ui.fond(android.graphics.Color.WHITE, dp(14).toFloat(), Ui.BLEU, dp(2))
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }
        val historique = Ui.colonne(this)
        fun rafraichir() { historique.removeAllViews(); historique.addView(Discussion.bulles(this)) }
        val defile = ScrollView(this).apply { addView(historique) }
        val bas = { defile.post { defile.fullScroll(android.view.View.FOCUS_DOWN) }; Unit }
        actualiser = { rafraichir(); bas() }

        val page = Ui.colonne(this).apply {
            setBackgroundColor(Ui.FOND)
            setPadding(dp(16), dp(16), dp(16), dp(16))
            fitsSystemWindows = true
            addView(defile, LinearLayout.LayoutParams(-1, 0, 1f))
            saisie.minLines = 2
            saisie.maxLines = 4
            addView(saisie, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(10) })
            addView(Ui.rangee(context,
                Ui.picto(context, R.drawable.ic_envoyer, "Envoyer", Ui.VERT) {
                    val texte = saisie.text.toString().trim()
                    if (texte.isEmpty()) Toast.makeText(context, "Écrivez d'abord votre réponse.", Toast.LENGTH_SHORT).show()
                    else {
                        ServiceSeance.courante?.repondre(texte)     // ajoutée à la discussion, la fenêtre reste ouverte
                        Reponse.effacer(context)
                        saisie.setText("")
                    }
                },
                Ui.picto(context, R.drawable.ic_fermer, "Fermer", Ui.GRIS) { finish() }))
        }
        setContentView(page)
        saisie.requestFocus()
    }
}
