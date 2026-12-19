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

/** Lot M22 — la réponse du serveur porte l'en-tête et la signature du DG de AutresParamètresDOC. */
class RecuBiologDocTest {
    @Test fun lectureDesParametresDoc() {
        val j = org.json.JSONObject("""{"entete":{"nom":"C"},"dossier":"1","doc":{"ligne1":"CLINIQUE X","ligne2":"Hôpital","sign_labo":"Dr L","sign_dg":"Dr D"}}""")
        val d = lireDonneesBiolog(j)
        assertEquals("CLINIQUE X", d.ligne1); assertEquals("Hôpital", d.ligne2); assertEquals("Dr D", d.signDg); assertEquals("Dr L", d.signLabo)
        assertEquals("", lireDonneesBiolog(org.json.JSONObject("{}")).ligne1)
    }
}
