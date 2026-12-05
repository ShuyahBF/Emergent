package bf.sawali.loois

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Contrat avec SAWALI : les fichiers de `src/test/resources/contrat` sont les VRAIES réponses du serveur (produites par le banc d'essai de SAWALI,
 * backend/tests/test_android_loois_lot475.py). Si SAWALI change un nom de champ, ces tests le signalent avant la publication de l'application.
 */
class ContratSawaliTest {
    private fun charger(nom: String) = JSONObject(javaClass.getResource("/contrat/$nom.json")!!.readText(Charsets.UTF_8))

    @Test fun enregistrementEtStatut() {
        val e = charger("enregistrer")
        assertTrue(e.getString("jeton").isNotBlank()); assertTrue(e.getString("appareil_id").isNotBlank())
        val s = lireStatut(e)
        assertFalse(s.autorise); assertEquals("interdit", s.etat); assertTrue(s.message.contains("interdit", ignoreCase = true))     // nouvel appareil : interdit
        val a = lireStatut(charger("statut"))
        assertTrue(a.autorise); assertEquals("docx=CMC", a.zone); assertEquals("myAurora-CMC", a.base); assertEquals("CMC", a.client); assertEquals("Awa", a.nomUtilisateur)
    }

    @Test fun connexion() {
        val c = charger("connexion")
        assertEquals("JETON-DE-SESSION-DE-TEST", c.getString("session"))
        val u = c.getJSONObject("utilisateur"); assertEquals("tassembh", u.getString("login")); assertEquals("Biolog", u.getString("espace"))
        val d = lireDroits(c.getJSONObject("droits"))
        assertTrue(d.caisse); assertTrue(d.corrections); assertFalse(d.voirTousLesRecus); assertFalse(d.administrateur); assertFalse(d.consultationSeule)
    }

    @Test fun historiqueDeCaisse() {
        val l = lireListeRecus(charger("historique"))
        assertEquals(listOf("R-0003", "R-0001"), l.recus.map { it.reference })
        assertEquals("2026-11-26", l.date); assertEquals(17000.0, l.total, 0.001); assertFalse(l.tronque); assertEquals("TASSEMBH", l.portee)
        val r = l.recus[0]
        assertEquals("10:15", r.heure); assertEquals("2026-11-26", r.dateVente); assertEquals("Awa BADINI", r.patient); assertEquals(15000.0, r.montant, 0.001); assertEquals("TASSEMBH", r.caissier)
    }

    @Test fun detailDuRecu() {
        val d = lireDetail(charger("recu"))
        assertEquals("R-0003", d.recu.reference); assertEquals(15000.0, d.total, 0.001); assertEquals(30, d.validiteClinique); assertTrue(d.aCorriger)
        val (ped, cons) = d.lignes
        assertEquals("Consultation pédiatrique", ped.designation); assertEquals("OUEDRAOGO Paul", ped.medecin); assertEquals(60, ped.joursValiditePropre); assertTrue(ped.necessiteCorrection)
        assertEquals("2027-01-24 23:59:59", ped.dateExpiration); assertEquals(10000.0, ped.montant, 0.001)
        assertNull(cons.joursValiditePropre); assertFalse(cons.necessiteCorrection); assertEquals(30, cons.joursValiditeEffective); assertEquals(5000.0, cons.montant, 0.001); assertEquals(2.0, cons.quantite, 0.001)
    }

    @Test fun vidReglEtViseDuRecu() {
        // Lot M5 : caissier, VID (vendeur), réglé et visé viennent du serveur ; un champ absent reste « inconnu » (null), jamais « non »
        val d = lireDetail(charger("recu"))
        assertEquals("TASSEMBH", d.recu.caissier); assertEquals("ASI01", d.infos.vid); assertEquals(true, d.infos.regle); assertEquals(false, d.infos.vise); assertEquals(15000.0, d.infos.montantRegle!!, 0.001)
        val ancien = lireDetail(JSONObject(charger("recu").toString()).apply { remove("infos") })
        assertEquals("", ancien.infos.vid); assertNull(ancien.infos.regle); assertNull(ancien.infos.vise); assertNull(ancien.infos.montantRegle)
    }

    @Test fun modificationDeRegleEtVisePuisRelecture() {
        // Lots M6-M7 : après l'écriture dans HFSQL, la réponse du serveur est la RELECTURE de la base (reçu et infos), jamais les valeurs envoyées
        val m = charger("modifier")
        assertEquals("0461/2026", m.getString("reference"))
        val i = lireInfos(m.getJSONObject("infos")); val r = lireRecu(m.getJSONObject("recu"))
        assertEquals("MED07", i.vid); assertEquals(40000.0, i.montantTotal!!, 0.001)
        assertEquals(15000.0, r.partAssure, 0.001); assertEquals(25000.0, r.partAssureur, 0.001)                 // les deux parts relues dans la base (somme = total)
    }

    @Test fun factureAssureeMontantPpcEtParts() {
        val d = lireDetail(charger("recu_assure"))
        assertEquals("0461/2026", d.recu.reference); assertEquals(80.0, d.recu.ppc, 0.001); assertEquals(8000.0, d.recu.partAssure, 0.001); assertEquals(32000.0, d.recu.partAssureur, 0.001)
        assertEquals(40000.0, d.infos.montantTotal!!, 0.001)
        assertEquals(d.infos.montantTotal!!, d.recu.partAssure + d.recu.partAssureur, 0.001)                      // total = part assuré + part assureur
    }

    @Test fun saisieDesParts() {
        assertEquals(12000.5, lireNombreSaisi("12 000,5")!!, 0.001); assertEquals(0.0, lireNombreSaisi("0")!!, 0.001)
        assertNull(lireNombreSaisi("")); assertNull(lireNombreSaisi("abc")); assertNull(lireNombreSaisi("-5")); assertNull(lireNombreSaisi("1e999"))
        assertEquals("15000", formaterNombreSaisi(15000.0)); assertEquals("12000.50", formaterNombreSaisi(12000.5)); assertEquals("0", formaterNombreSaisi(40000.0 - 40000.0))
    }

    @Test fun rechercheDUnRecuParSonNumero() {
        val r = lireRecherche(charger("recherche"))
        assertEquals("R-0003", r.numero); assertEquals(listOf("R-0003"), r.recus.map { it.reference }); assertEquals("TASSEMBH", r.recus[0].caissier)
    }

    @Test fun correctionsDeRecus() {
        val l = lireListeRecus(charger("corrections"))
        assertEquals(1, l.nombreACorriger); assertEquals(listOf("R-0003", "R-0001"), l.recus.map { it.reference })
        assertTrue(l.recus[0].aCorriger); assertEquals(1, l.recus[0].lignesACorriger); assertFalse(l.recus[1].aCorriger)
    }

    @Test fun statutAvecServeursLocauxEtTicket() {
        val s = lireStatut(charger("statut_local"))
        assertTrue(s.autorise)
        assertEquals(listOf("http://192.168.1.11:8750", "http://192.168.1.10:8750"), s.serveursLocaux)                       // adresses de passerelle remontées par Loois, la plus récente d'abord
        assertTrue(s.ticketLocal.startsWith("eyJ"))
        assertEquals(4102444800L, expirationTicket(s.ticketLocal))                                                           // échéance lue dans le ticket (affichage seulement)
        assertEquals("01/01/2100 00:00", dateHeureDepuisSecondes(4102444800L))
        // le statut gardé sur le téléphone ne contient JAMAIS le ticket
        val garde = statutVersJson(s)
        assertFalse(garde.contains("ticket")); val relu = statutDepuisJson(garde)!!
        assertEquals("myAurora-CMC", relu.base); assertEquals("docx=CMC", relu.zone); assertEquals("", relu.ticketLocal); assertTrue(relu.autorise)
    }

    @Test fun adressesLocalesFiltreesEtTicketIllisible() {
        val a = org.json.JSONArray("""[{"url":"http://192.168.1.10:8750/"},{"url":"http://8.8.8.8:8750"},{"url":"http://192.168.1.10:8750"},{"url":"https://passerelle.exemple.bf"},{"poste":"sans url"}]""")
        assertEquals(listOf("http://192.168.1.10:8750", "https://passerelle.exemple.bf"), adressesLocales(a))                  // publique refusée, doublon et barre finale nettoyés
        assertEquals(emptyList<String>(), adressesLocales(null))
        assertNull(expirationTicket(null)); assertNull(expirationTicket("pas.un.ticket")); assertNull(expirationTicket("a.b.c")); assertNull(statutDepuisJson("pas du json")); assertNull(statutDepuisJson(""))
        // un statut sans accès local (aucun service Loois ne s'est signalé) : aucune adresse, aucun ticket
        val sans = lireStatut(charger("statut"))
        assertEquals(emptyList<String>(), sans.serveursLocaux); assertEquals("", sans.ticketLocal)
    }

    @Test fun tableauDeBordDuJour() {
        // Connexion d'un profil « client » : le droit du tableau de bord est lu
        assertTrue(lireDroits(charger("connexion_client").getJSONObject("droits")).tableauDeBord)
        val t = lireTableau(charger("tableau"))
        assertEquals("2026-11-26", t.date); assertEquals(4, t.nombre)
        assertEquals(25600.5, t.total, 0.001); assertEquals(3, t.parCaissier.size)
        assertEquals("TASSEMBH", t.parCaissier[0].caissier); assertEquals(17000.0, t.parCaissier[0].montant, 0.001)
    }

    @Test fun tableauDeBordSemaine() {
        val w = lireSemaine(charger("semaine"))
        assertEquals(7, w.jours.size); assertEquals("2026-11-26", w.jours.last().date); assertEquals(4, w.jours.last().nombre)
    }

    @Test fun montantsCourtsDesGraphiques() {
        assertEquals("800", formaterMontantCourt(800.0)); assertEquals("25,6 k", formaterMontantCourt(25600.0)); assertEquals("1,3 M", formaterMontantCourt(1250000.0))
        assertEquals("26/11", jourCourt("2026-11-26"))
    }

    @Test fun connexionRapideConfigListeEtSession() {
        val cfg = lireConfigRapide(charger("rapide_config"))
        assertTrue(cfg.google); assertEquals("cid.apps.googleusercontent.com", cfg.googleClientId); assertEquals("api.sawalismartsystems.com", cfg.rpId)
        val l = lireLiaisons(charger("rapide_liste"))
        assertEquals(setOf("google", "biometrie"), l.map { it.methode }.toSet())
        assertEquals("a***@gmail.com", l.first { it.methode == "google" }.detail)
        // La connexion rapide rend la MÊME réponse que la connexion par mot de passe
        val r = charger("rapide_connexion")
        assertTrue(r.getString("session").isNotBlank()); assertEquals("tassembh", r.getJSONObject("utilisateur").getString("login")); assertTrue(lireDroits(r.getJSONObject("droits")).caisse)
    }

    // ------------------------------------------------------------------------------------------------ lot M14 : médecins (SAWALI lot 510)
    @Test fun medecins() {
        val l = lireListeMedecins(charger("medecins_liste"))
        assertEquals(4, l.total); assertFalse(l.tronque); assertEquals(listOf(Specialite("GYN", "GYNÉCOLOGIE OBSTÉTRIQUE"), Specialite("PED", "PÉDIATRIE"), Specialite("PRS", "PRESTATIONS ET SERVICES")), l.domaines)
        val o = l.medecins.first { it.id == "00013" }; assertEquals("GYN", o.domaine); assertEquals("GYNÉCOLOGIE OBSTÉTRIQUE", o.domaineLibelle)       // code enregistré, intitulé affiché
        assertTrue(l.medecins.first().enActivite)                                           // les actifs d'abord
        val b = l.medecins.first { it.id == "00004" }
        assertEquals("BONKOUNGOU", b.nom); assertEquals("HAMIDOU", b.prenoms); assertEquals("78180450", b.cellulaire); assertEquals(5.0, b.commission, 0.001); assertEquals(10.0, b.retenue, 0.001)
        val e = charger("medecin_enregistrer")
        assertTrue(e.getBoolean("ajoute")); val m = lireMedecin(e.getJSONObject("medecin"))
        assertEquals("00014", m.id); assertEquals("SAWADOGO", m.nom); assertEquals("PED", m.domaine); assertEquals("PÉDIATRIE", m.domaineLibelle); assertTrue(m.enActivite)
    }

    // ------------------------------------------------------------------------------------------------ lot M15 : tiers (SAWALI lot 513, écrans calqués sur Biolog)
    @Test fun tiers() {
        val l = lireListeTiers(charger("tiers_liste"))
        assertEquals(TYPE_PRENEUR, l.type); assertEquals(2, l.fiches.size); assertFalse(l.aSuite); assertEquals(2, l.suivant); assertEquals(listOf("SARL"), l.formes)       // 2 fiches < 200 : pas de suite
        assertEquals(setOf("ALLIANZ", "SONAR ASSURANCES"), l.assurances.map { it.code }.toSet())
        val air = l.fiches.first { it.id == "AIR BURKINA" }
        assertEquals("AIR BURKINA 80%", air.nom); assertEquals(80, air.ppc); assertEquals(1600.0, air.partFixe, 0.001); assertEquals(8000.0, air.plafond, 0.001); assertEquals(45, air.limiteBons); assertEquals("ALLIANZ", air.codeAssurance)
        // liste des assurances : pénalités, date d'effet, souscripteurs affiliés
        val a = lireListeTiers(charger("tiers_liste_assurance"))
        val allianz = a.fiches.first { it.id == "ALLIANZ" }
        assertTrue(allianz.penalites); assertEquals("2026-01-01", allianz.dateEffet); assertEquals(15.0, allianz.pctPenalite, 0.001)
        assertEquals(listOf("AIR BURKINA"), a.souscripteurs.map { it.id })
        // fiche enregistrée : le code est attribué par SAWALI (nom sans pourcentage, puis avec pourcentage si pris)
        val e = charger("tiers_enregistrer")
        assertTrue(e.getBoolean("ajoute")); val t = lireTiers(e.getJSONObject("fiche"))
        assertEquals("INT", t.typePpc); assertEquals("INTERNE", TYPES_PPC.first { it.code == t.typePpc }.libelle); assertEquals("AIR BURKINA100", t.id); assertEquals("Air Burkina SA", t.raisonSociale); assertEquals("BF-1", t.rccm); assertEquals("ALLIANZ", t.codeAssurance)
        // contrôles faits sur le téléphone avant l'envoi
        assertNull(erreurTiers(TYPE_PRENEUR, t)); assertNotNull(erreurTiers(TYPE_PRENEUR, t.copy(nom = " "))); assertNotNull(erreurTiers(TYPE_PRENEUR, t.copy(ppc = 101))); assertNotNull(erreurTiers(TYPE_PRENEUR, t.copy(email = "x@")))
        assertNotNull(erreurTiers(TYPE_ASSURANCE, t.copy(dateEffet = "31/01/2026"))); assertNull(erreurTiers(TYPE_ASSURANCE, t.copy(dateEffet = "2026-01-31")))
        assertTrue(tiersCorrespond(air, "burkina")); assertFalse(tiersCorrespond(air, "sonar")); assertEquals("1 600", milliers(1600.0))
        val j = tiersVersJson(TYPE_PRENEUR, Tiers(nom = "X", ppc = 60), true); assertTrue(j.getBoolean("nouveau")); assertEquals("", j.getString("id")); assertEquals(60, j.getInt("ppc"))
    }

    // ------------------------------------------------------------------------------------------------ lot M16 : Registre des prestations (SAWALI lot 514)
    @Test fun registre() {
        val p = lirePageRegistre(charger("registre_lire"))
        assertEquals(2, p.lignes.size); assertFalse(p.aSuite); assertEquals(2, p.suivant); assertEquals(2, p.recusLus)
        val l0 = p.lignes[0]; val l1 = p.lignes[1]
        assertEquals("R-202683991", l0.reference); assertEquals("CONSULTATION GENERALE (-)", l0.produit); assertEquals("DIALLO KARFA", l0.patient); assertEquals("", l0.prestataire); assertEquals(8000.0, l0.montant, 0.001)
        assertEquals("M7", l1.codePrestataire); assertEquals("BARRAALI (DR)", l1.identitePrestataire); assertEquals("BARRAALI (DR)", l1.prestataire)
        assertEquals(listOf("M7", "M9"), p.medecins.map { it.code }); assertEquals("TRAORE Ali (DR)", p.medecins[1].identite); assertEquals(setOf("NEURO", "CONSULT"), p.domaines.map { it.code }.toSet())
        assertTrue(l0.cle != l1.cle)
        assertEquals("CL1", l0.codeClient); assertEquals(listOf("CL1", "CL2"), p.souscripteurs.map { it.code }); assertEquals("AIR BURKINA", p.souscripteurs[0].libelle)   // filtre souscripteur
        val c = charger("registre_corriger")
        assertEquals(1, c.getInt("corrigees")); assertEquals("mis_a_jour", c.getJSONArray("resultats").getJSONObject(0).getString("rapprochement")); assertEquals("M9", c.getString("code_prestataire")); assertEquals("TRAORE Ali (DR)", c.getString("identite_prestataire")); assertTrue(c.getJSONArray("resultats").getJSONObject(0).getBoolean("ok"))
    }

    @Test fun registrePeriodeEtDroit() {
        assertNull(erreurPeriodeRegistre("2026-10-03", "2026-10-03")); assertNotNull(erreurPeriodeRegistre("03/10/2026", "2026-10-03")); assertNotNull(erreurPeriodeRegistre("2026-10-05", "2026-10-03"))
        assertNotNull(erreurPeriodeRegistre("2026-10-01", "2026-12-31")); assertNull(erreurPeriodeRegistre("2026-10-01", "2026-11-01"))
        val j = java.time.LocalDate.of(2026, 12, 5)
        assertEquals("2026-12-04" to "2026-12-04", periodeRegistre("Hier", j)); assertEquals("2026-11-29" to "2026-12-05", periodeRegistre("7 derniers jours", j))
        assertEquals("2026-12-01" to "2026-12-05", periodeRegistre("Mois en cours", j)); assertEquals("2026-12-05" to "2026-12-05", periodeRegistre("Aujourd'hui", j))
        assertTrue(lireDroits(JSONObject().put("registre", true)).registre); assertFalse(lireDroits(JSONObject()).registre)
        assertTrue(lireDroits(JSONObject().put("journal_sql", true)).journalSql); assertFalse(lireDroits(JSONObject()).journalSql)
        val jr = lireJournalSql(JSONObject("""{"requetes":[{"quand":"2026-12-05T10:02:11+00:00","sql":"SELECT 1","etat":"terminee","ok":true,"machine":"SRV","par":"Android x","message":""}]}"""))
        assertEquals("05/12/2026 10:02:11", jr[0].quandAffiche); assertEquals("SRV", jr[0].machine); assertEquals(true, jr[0].ok)
    }
}
