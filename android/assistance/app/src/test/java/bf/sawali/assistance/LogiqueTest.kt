package bf.sawali.assistance

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class LogiqueTest {
    @Test fun zones_modifiees() {
        val a = IntArray(640 * 640)
        assertEquals(listOf(Logique.Zone(0, 0, 640, 640)), Logique.zonesModifiees(null, a, 640, 640))
        assertEquals(emptyList<Logique.Zone>(), Logique.zonesModifiees(a, a.copyOf(), 640, 640))
        val b = a.copyOf().also { it[70 * 640 + 70] = 1; it[70 * 640 + 130] = 1 }
        assertEquals(listOf(Logique.Zone(64, 64, 128, 64)), Logique.zonesModifiees(a, b, 640, 640))
        assertEquals(listOf(Logique.Zone(0, 0, 640, 640)), Logique.zonesModifiees(a, IntArray(640 * 640) { 1 }, 640, 640))
    }

    @Test fun trames() {
        val t = Logique.trameTuile(Logique.Zone(256, 1, 64, 2), byteArrayOf(9))
        assertArrayEquals(byteArrayOf(1, 0, 0, 0, 1, 1, 0, 64, 0, 2, 0, 9), t)
        val f = Logique.trameFichier(258, byteArrayOf(7, 8), 2)
        assertArrayEquals(byteArrayOf(3, 2, 1, 0, 0, 7, 8), f)
        assertEquals(258L, Logique.identifiantTrame(f))
    }

    @Test fun chemins_sans_remontee() {
        assertEquals(listOf("Dossier partagé", "a"), Logique.morceaux("Dossier partagé\\..\\a\\"))
        assertEquals("secret.txt", Logique.nomSur("../../secret.txt"))
        assertEquals("fichier", Logique.nomSur(".."))
    }

    @Test fun destination_des_fichiers_recus() {
        assertEquals(true, Logique.versDossierChoisi("", true, "Fichiers reçus"))
        assertEquals(true, Logique.versDossierChoisi("Dossier partagé\\a", true, "Fichiers reçus"))
        assertEquals(false, Logique.versDossierChoisi("Fichiers reçus", true, "Fichiers reçus"))
        assertEquals(false, Logique.versDossierChoisi("", false, "Fichiers reçus"))
    }

    @Test fun taille_de_capture() {
        assertEquals(Pair(720, 1600), Logique.tailleCapture(1080, 2400, 100))
        assertEquals(Pair(360, 800), Logique.tailleCapture(1080, 2400, 50))
    }

    @Test
    fun bandeauSelonQuiPilote() {
        assertEquals("Votre compte contrôle cet écran", Logique.bandeau("Clinique (abonné)", true))
        assertEquals("Le support voit votre écran", Logique.bandeau("Awa", false))
    }

    // Liaison directe : une grosse trame est découpée, chaque morceau garde le type et l'identifiant du fichier
    @Test fun trame_decoupee_pour_la_liaison_directe() {
        val trame = ByteArray(5 + 25) { it.toByte() }
        val morceaux = Logique.decouperTrame(trame, 15)
        org.junit.Assert.assertEquals(3, morceaux.size)
        morceaux.forEach { org.junit.Assert.assertArrayEquals(trame.copyOfRange(0, 5), it.copyOfRange(0, 5)) }
        org.junit.Assert.assertArrayEquals(trame.copyOfRange(5, 30), morceaux.fold(ByteArray(0)) { a, m -> a + m.copyOfRange(5, m.size) })
        org.junit.Assert.assertEquals(1, Logique.decouperTrame(trame, 100).size)
    }
}
