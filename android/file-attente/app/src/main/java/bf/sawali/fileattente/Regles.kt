package bf.sawali.fileattente

import android.view.KeyEvent

/** Règles pures de l'application (testées sans télé). */
object Regles {
    /** L'adresse ouverte : l'écran de file d'attente, avec le nom et la version de l'application (affichés en bas de l'écran). */
    fun adresse(base: String, version: String) = "$base?app=android&v=$version"

    /** Seul l'écran de file d'attente s'ouvre dans l'application : toute autre adresse est refusée. */
    fun permise(adresse: String, base: String): Boolean {
        val racine = base.substringBeforeLast("/tv")                 // https://…/api/file-attente
        return adresse == base || adresse.startsWith("$base?") || adresse.startsWith("$racine/")
    }

    /** Les annonces « la télé vient de s'allumer » (la seconde vient de certains fabricants). */
    fun estAllumage(action: String?) = action == "android.intent.action.BOOT_COMPLETED" || action == "android.intent.action.QUICKBOOT_POWERON"

    /** Ouvrir l'écran à l'allumage : libre avant Android 10 (niveau 29), soumis à l'autorisation « afficher par-dessus » ensuite. */
    fun demarragePossible(niveau: Int, autorise: Boolean) = niveau < 29 || autorise

    /** Le bouton OK de la télécommande vaut la touche Entrée pour la page (il « clique » le bouton encadré). */
    fun touche(code: Int): Int = when (code) {
        KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_NUMPAD_ENTER, KeyEvent.KEYCODE_BUTTON_A -> KeyEvent.KEYCODE_ENTER
        else -> code
    }
}
