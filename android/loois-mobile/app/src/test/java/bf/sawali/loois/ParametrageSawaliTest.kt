package bf.sawali.loois

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Lot M11 : réglages décidés dans SAWALI et profil complet de l'appareil gardé (chiffré) pour travailler sans Internet. */
class ParametrageSawaliTest {
    private val statut = lireStatut(JSONObject("""{"etat":"autorise","autorise":true,"profil":"super_admin","zone":"docx=IPM","base":"myAurora-IPM","client_code":"IPM",
        "zones":[{"zone":"docx=IPM","libelle":"Biolog — IPM","base":"myAurora-IPM"},{"zone":"doc=CMC","libelle":"Aizenta — CMC","base":"myAizenta-CMC"}],
        "reglages":{"mode":"local","url_locale":"http://192.168.100.254:4900/"},"serveurs_locaux":[{"url":"http://192.168.0.7:8750"}],"ticket_local":"T.T.T"}"""))

    @Test fun reglagesLusDuStatut() {
        assertEquals(Reglages("local", listOf("http://192.168.100.254:4900")), statut.reglages)
        // Lot M12 : jusqu'à 5 adresses, doublons et adresses refusées retirés
        assertEquals(listOf("http://192.168.0.7:8750", "http://10.0.0.2:8750"),
            lireReglages(JSONObject("""{"mode":"auto","urls_locales":["http://192.168.0.7:8750/","http://41.1.1.1:8750","http://192.168.0.7:8750","http://10.0.0.2:8750"]}"""))!!.urlsLocales)
        assertEquals("super_admin", statut.profilAppareil)
        assertEquals(Reglages("auto", emptyList()), lireReglages(JSONObject("""{"mode":"wifi","url_locale":"http://41.138.1.2:8750"}""")))   // mode inconnu, adresse publique en http : refusés
        assertNull(lireReglages(JSONObject("{}")))                                                                                   // ancien serveur : rien à appliquer
    }

    @Test fun profilCompletGardeSansLeTicket() {
        val texte = statutVersJson(statut)
        val relu = statutDepuisJson(texte)!!
        assertEquals(statut.copy(ticketLocal = ""), relu)                       // tout le profil est gardé (zones, réglages, passerelles)…
        assertEquals(false, texte.contains("T.T.T"))                           // … mais jamais le ticket (gardé à part, chiffré)
        assertNull(statutDepuisJson(""))                                        // profil absent : aucune connexion sans Internet
        assertNull(statutDepuisJson("illisible"))
    }
}
