package bf.sawali.loois

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Lot M21 — contrôle de la conversion d'un montant en lettres (phrase du reçu Biolog). */
class RecuBiologTest {
    @Test fun montantEnLettres() {
        assertEquals("zéro", EnLettres.convertir(0).lowercase())
        assertTrue(EnLettres.convertir(1000).lowercase().contains("mille"))
        assertTrue(EnLettres.convertir(21).lowercase().contains("vingt"))
    }
}
