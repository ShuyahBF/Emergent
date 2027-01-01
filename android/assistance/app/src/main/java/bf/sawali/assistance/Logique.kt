package bf.sawali.assistance

/** Règles PURES (sans Android) : découpage de l'image en tuiles, en-tête des trames, chemins, noms de fichiers. */
object Logique {
    const val TUILE = 64
    const val TAILLE_MAX_FICHIER = 2L * 1024 * 1024 * 1024
    const val MORCEAU = 256 * 1024
    /** Taille qu'un canal direct (WebRTC) accepte partout. */
    const val TRAME_DIRECTE = 60 * 1024

    /** Une trame de fichier (type + identifiant, 5 octets) trop grosse devient plusieurs trames avec le même en-tête. */
    fun decouperTrame(trame: ByteArray, max: Int = TRAME_DIRECTE): List<ByteArray> {
        if (trame.size <= max) return listOf(trame)
        val entete = trame.copyOfRange(0, 5)
        return (5 until trame.size step max - 5).map { debut -> entete + trame.copyOfRange(debut, minOf(trame.size, debut + max - 5)) }
    }

    /** Texte du bandeau rouge : l'abonné qui pilote lui-même n'est pas « le support ». */
    fun bandeau(technicien: String, controle: Boolean): String {
        val verbe = if (controle) "contrôle" else "voit"
        return if (technicien.endsWith("(abonné)")) "Votre compte $verbe cet écran" else "Le support $verbe votre écran"
    }

    data class Zone(val x: Int, val y: Int, val largeur: Int, val hauteur: Int)

    /**
     * Zones modifiées entre deux images (pixels ligne par ligne). Les tuiles voisines d'une même rangée sont réunies.
     * Plus de la moitié des tuiles modifiées, ou aucune image précédente → l'image entière.
     */
    fun zonesModifiees(avant: IntArray?, apres: IntArray, largeur: Int, hauteur: Int): List<Zone> {
        val complet = listOf(Zone(0, 0, largeur, hauteur))
        if (avant == null || avant.size != apres.size) return complet
        val zones = ArrayList<Zone>()
        var modifiees = 0
        var total = 0
        var y = 0
        while (y < hauteur) {
            val h = minOf(TUILE, hauteur - y)
            var debut = -1
            var x = 0
            while (x < largeur) {
                val l = minOf(TUILE, largeur - x)
                total++
                if (differe(avant, apres, largeur, x, y, l, h)) {
                    modifiees++
                    if (debut < 0) debut = x
                } else if (debut >= 0) {
                    zones.add(Zone(debut, y, x - debut, h)); debut = -1
                }
                x += TUILE
            }
            if (debut >= 0) zones.add(Zone(debut, y, largeur - debut, h))
            y += TUILE
        }
        return if (modifiees * 2 > total) complet else zones
    }

    private fun differe(a: IntArray, b: IntArray, largeur: Int, x: Int, y: Int, l: Int, h: Int): Boolean {
        for (ligne in y until y + h) {
            var i = ligne * largeur + x
            val fin = i + l
            while (i < fin) { if (a[i] != b[i]) return true; i++ }
        }
        return false
    }

    /** Trame « tuile » : type 1, écran, x, y, largeur, hauteur (entiers 16 bits petit-boutiste) puis le JPEG. */
    fun trameTuile(z: Zone, jpeg: ByteArray): ByteArray {
        val t = ByteArray(11 + jpeg.size)
        t[0] = 1
        intArrayOf(0, z.x, z.y, z.largeur, z.hauteur).forEachIndexed { i, v ->
            t[1 + 2 * i] = (v and 0xFF).toByte()
            t[2 + 2 * i] = ((v shr 8) and 0xFF).toByte()
        }
        jpeg.copyInto(t, 11)
        return t
    }

    /** Trame d'un morceau de fichier envoyé au technicien : type 3, identifiant 32 bits petit-boutiste, données. */
    fun trameFichier(id: Long, donnees: ByteArray, taille: Int): ByteArray {
        val t = ByteArray(5 + taille)
        t[0] = 3
        for (i in 0 until 4) t[1 + i] = ((id shr (8 * i)) and 0xFF).toByte()
        donnees.copyInto(t, 5, 0, taille)
        return t
    }

    fun identifiantTrame(t: ByteArray): Long =
        (0 until 4).fold(0L) { v, i -> v or ((t[1 + i].toLong() and 0xFF) shl (8 * i)) }

    /** Chemin virtuel envoyé par la visionneuse (elle écrit « \ ») → liste de dossiers, sans remontée possible. */
    fun morceaux(chemin: String): List<String> =
        chemin.replace('\\', '/').split('/').map { it.trim() }.filter { it.isNotEmpty() && it != "." && it != ".." }

    /**
     * Un fichier reçu va-t-il dans le dossier choisi par la personne ? Oui dès qu'il y en a un, sauf si le technicien vise
     * expressément « Fichiers reçus » (Téléchargements).
     */
    fun versDossierChoisi(base: String, dossierChoisi: Boolean, recus: String): Boolean =
        dossierChoisi && morceaux(base).firstOrNull() != recus

    /** Nom de fichier reçu : sans chemin ni caractère interdit. */
    fun nomSur(nom: String): String {
        val n = nom.replace('\\', '/').substringAfterLast('/').map { if (it < ' ' || it in "<>:\"|?*") '_' else it }
            .joinToString("").trim().trim('.')
        return n.take(150).ifEmpty { "fichier" }
    }

    /** Taille de capture : côté long limité à 1600 points à 100 %, puis échelle demandée par le technicien (pairs). */
    fun tailleCapture(largeur: Int, hauteur: Int, echelle: Int): Pair<Int, Int> {
        val long = maxOf(largeur, hauteur).coerceAtLeast(1)
        val f = minOf(1.0, 1600.0 / long) * echelle.coerceIn(25, 100) / 100.0
        return Pair((Math.round(largeur * f).toInt() / 2 * 2).coerceAtLeast(2), (Math.round(hauteur * f).toInt() / 2 * 2).coerceAtLeast(2))
    }
}
