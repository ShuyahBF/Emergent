package bf.sawali.loois

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Lot M10 : choix de la zone au lancement (téléphone du super-administrateur autorisé à plusieurs zones). */
class ChoixZoneTest {
    private val statut = lireStatut(JSONObject("""{"etat":"autorise","autorise":true,"zone":"docx=CMC","base":"myAurora-CMC","client_code":"CMC",
        "zones":[{"zone":"docx=CMC","libelle":"Biolog — CMC","base":"myAurora-CMC"},{"zone":"docx=PHL","libelle":"Biolog — PHL (sans suffixe)","base":"myAurora"},
                 {"zone":"docx=PHL","libelle":"doublon","base":"x"},{"zone":"","libelle":"vide","base":""}],"zone_refusee":false}"""))

    @Test fun lectureDesZones() {
        assertEquals(listOf("docx=CMC", "docx=PHL"), statut.zones.map { it.zone })          // doublon et ligne vide ignorés
        assertEquals("Biolog — PHL (sans suffixe)", statut.zones[1].libelle)
        assertFalse(statut.zoneRefusee)
        val unique = lireStatut(JSONObject("""{"etat":"autorise","autorise":true,"zone":"docx=CMC"}"""))
        assertTrue(unique.zones.isEmpty())                                                   // ancienne réponse de SAWALI : zone unique
    }

    @Test fun ecranApresLeStatut() {
        assertEquals(Ecran.CHOIX_ZONE, ecranApresStatut(Ecran.DEMARRAGE, statut, zoneConfirmee = false))
        assertEquals(Ecran.CONNEXION, ecranApresStatut(Ecran.CHOIX_ZONE, statut, zoneConfirmee = true))
        assertEquals(Ecran.MENU, ecranApresStatut(Ecran.MENU, statut, zoneConfirmee = true))
        val unique = statut.copy(zones = emptyList())
        assertEquals(Ecran.CONNEXION, ecranApresStatut(Ecran.DEMARRAGE, unique, zoneConfirmee = false))   // zone unique : comme avant
        assertEquals(Ecran.ATTENTE_AUTORISATION, ecranApresStatut(Ecran.CONNEXION, statut.copy(autorise = false), zoneConfirmee = true))
    }

    @Test fun zoneProposeeAuLancement() {
        assertEquals("docx=PHL", zoneProposee(statut, "docx=PHL"))                          // la dernière zone choisie
        assertEquals("docx=CMC", zoneProposee(statut, "doc=PMT"))                           // plus permise : zone principale
        assertEquals("docx=CMC", zoneProposee(statut, ""))
        assertEquals("docx=CMC", zoneProposee(statut.copy(zones = emptyList()), "docx=PHL"))
    }
}
