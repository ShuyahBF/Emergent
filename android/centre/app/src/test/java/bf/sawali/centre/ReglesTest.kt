package bf.sawali.centre

import org.junit.Assert.*
import org.junit.Test

// ===== Le navigateur intégré reste sur SAWALI ; le nom d'un fichier reçu ne peut pas sortir du dossier =====
class ReglesTest {
    @Test fun seulSawaliResteDansLaFenetre() {
        assertTrue(resteDansLeCentre(ADRESSE_CENTRE))
        assertTrue(resteDansLeCentre("https://api.sawalismartsystems.com/api/centre/media/1"))
        assertFalse(resteDansLeCentre("https://wa.me/22600000000"))
        assertFalse(resteDansLeCentre("https://sawalismartsystems.com.exemple.net/centre"))
        assertFalse(resteDansLeCentre("http://sawalismartsystems.com/centre"))
    }

    @Test fun nomDeFichierSansChemin() {
        assertEquals("_secret.pdf", nomSur("../secret"))
        assertEquals("attestation.pdf", nomSur("attestation.pdf"))
    }
}
