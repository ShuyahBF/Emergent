package bf.sawali.centre

import java.net.URI

// ===== Règles sans Android, testées sur le PC =====

const val ADRESSE_CENTRE = "https://sawalismartsystems.com/centre"

/** Seules les pages de SAWALI restent dans la fenêtre ; tout autre lien (WhatsApp…) s'ouvre dehors. */
fun resteDansLeCentre(adresse: String): Boolean {
    val u = runCatching { URI(adresse) }.getOrNull() ?: return false
    val hote = u.host ?: return false
    return u.scheme == "https" && (hote == "sawalismartsystems.com" || hote.endsWith(".sawalismartsystems.com"))
}

/** Nom de fichier sans chemin ni caractère spécial. */
fun nomSur(nom: String): String = nom.replace(Regex("[^A-Za-z0-9._ -]"), "_").trim('.', ' ').take(60).ifBlank { "document" }.let { if (it.endsWith(".pdf")) it else "$it.pdf" }
