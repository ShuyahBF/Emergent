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
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp

/** Réponse écrite librement à un message reçu pendant une séance : grande zone de saisie, clavier ouvert. Rien n'est gardé. */
class Ecrire : Activity() {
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
        val page = Ui.colonne(this).apply {
            setBackgroundColor(Ui.FOND)
            setPadding(dp(20), dp(20), dp(20), dp(20))
            intent.getStringExtra("message")?.let { addView(Ui.texte(context, it, 20f, Ui.NUIT, true).apply { setPadding(0, 0, 0, dp(12)) }) }
            addView(saisie)
            addView(Ui.rangee(context,
                Ui.picto(context, R.drawable.ic_envoyer, "Envoyer", Ui.VERT) {
                    val texte = saisie.text.toString().trim()
                    if (texte.isEmpty()) Toast.makeText(context, "Écrivez d'abord votre réponse.", Toast.LENGTH_SHORT).show()
                    else {
                        ServiceSeance.courante?.repondre(texte)
                        Reponse.effacer(context)
                        Toast.makeText(context, "Réponse envoyée.", Toast.LENGTH_SHORT).show()
                        finish()
                    }
                },
                Ui.picto(context, R.drawable.ic_fermer, "Fermer", Ui.GRIS) { finish() }))
        }
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.FOND); fitsSystemWindows = true; addView(page) })
        saisie.requestFocus()
    }
}
