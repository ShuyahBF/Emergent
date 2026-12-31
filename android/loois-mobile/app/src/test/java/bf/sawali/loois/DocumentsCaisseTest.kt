package bf.sawali.loois

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.ByteArrayInputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.zip.ZipInputStream

/** Lot M17 — documents de caisse : tranches, jours sans facture (même règle que Loois Windows), Excel lu de nouveau avec un décodeur, PDF, lecture des réponses de SAWALI. */
@RunWith(RobolectricTestRunner::class)
class DocumentsCaisseTest {
    private fun d(s: String) = LocalDate.parse(s)

    private fun piece(ref: String, nature: String, date: String, montant: Double, pa: Double, pr: Double, regle: Boolean = true) =
        PieceCaisse(ref, nature, date, "AWA BADINI", "D1", regle, montant, pa, pr, 80.0, "ASSURANCE SOLIDARITÉ", "ASI2020")

    @Test fun `la periode est decoupee en tranches sans trou ni chevauchement`() {
        val t = tranchesDePeriode(d("2026-03-01"), d("2026-03-16"), 7)
        assertEquals(listOf(d("2026-03-01") to d("2026-03-07"), d("2026-03-08") to d("2026-03-14"), d("2026-03-15") to d("2026-03-16")), t)
        assertEquals(1, tranchesDePeriode(d("2026-03-01"), d("2026-03-01"), 7).size)
    }

    @Test fun `les periodes fausses ou trop longues sont refusees avec un message`() {
        assertNull(refusPeriode("2026-03-01", "2026-03-31", 31))
        assertNotNull(refusPeriode("2026-03-01", "2026-04-15", 31))
        assertNotNull(refusPeriode("2026-03-10", "2026-03-01", 31))
        assertNotNull(refusPeriode("n'importe quoi", "2026-03-01", 31))
        // lot M17.1 : une année entière (1er janvier → 18 décembre = 352 jours) passe avec la limite par défaut de 366 jours, pas avec 31
        assertNull(refusPeriode("2026-01-01", "2026-12-18", JOURS_PAR_DEFAUT)); assertNotNull(refusPeriode("2026-01-01", "2026-12-18", 31))
        assertEquals(366, JOURS_MAX_REGLABLE); assertEquals(7, JOURS_MIN_REGLABLE)
    }

    @Test fun `jours sans piece comme Loois - trou, longueur, jours voisins, jamais le futur ni un jour non lu`() {
        val comptes = mapOf(d("2026-03-16") to 5, d("2026-03-17") to 3, d("2026-03-18") to 0, d("2026-03-19") to 0, d("2026-03-20") to 4, d("2026-03-21") to 0, d("2026-03-22") to 2)
        val r = joursSansPiece(comptes, d("2026-03-16"), d("2026-03-22"), d("2026-12-18"))
        assertEquals(listOf(d("2026-03-18"), d("2026-03-19"), d("2026-03-21")), r.map { it.jour })
        assertEquals(listOf(2, 2, 1), r.map { it.joursDeSuite })
        assertEquals(d("2026-03-17"), r[0].derniereAvant); assertEquals(d("2026-03-20"), r[0].premiereApres)
        assertEquals(d("2026-03-20"), r[2].derniereAvant); assertEquals(d("2026-03-22"), r[2].premiereApres)
        // jours à venir : jamais comptés
        assertTrue(joursSansPiece(mapOf(d("2026-12-18") to 1), d("2026-12-18"), d("2026-12-25"), d("2026-12-18")).isEmpty())
        // un jour NON LU n'est jamais déclaré « sans pièce »
        assertTrue(joursSansPiece(mapOf(d("2026-03-16") to 2), d("2026-03-16"), d("2026-03-18"), d("2026-12-18")).isEmpty())
    }

    @Test fun `les colonnes de l'historique sont celles du tableau de Loois et la ligne d'export les suit`() {
        assertEquals(listOf("Référence", "Patient", "N° Dossier", "ID Patient", "Date/Heure", "Réglé", "Montant", "Part Assuré", "Part Assureur", "% PEC", "Pour (client preneur en charge)", "Caissier"), COLONNES_HISTORIQUE.map { it.titre })
        val l = ligneHistorique(piece("0461/2026", "facture", "2026-03-17 11:00:00", 40000.0, 8000.0, 32000.0))
        assertEquals(COLONNES_HISTORIQUE.size, l.size)
        assertEquals(LocalDateTime.of(2026, 3, 17, 11, 0, 0), l[4]); assertEquals("Oui", l[5])
        // lot M22.4 : l'ID patient (Matricule de VenteClinique) suit le n° de dossier ; vide quand le serveur ne l'a pas envoyé
        assertEquals("", l[3])
        assertEquals("00012345", ligneHistorique(piece("R-202600001", "recu", "2026-03-17 11:00:00", 1000.0, 1000.0, 0.0).copy(matricule = "00012345"))[3])
        val lue = lirePiecesTranche(org.json.JSONObject("""{"pieces":[{"reference":"R-202600001","matricule":"00012345"}]}""")).first.single()
        assertEquals("00012345", lue.matricule)
        // règle 3 : nombres à droite, en-tête compris ; règle 25 : totaux sur les montants seulement (jamais sur le pourcentage)
        assertTrue(COLONNES_HISTORIQUE[6].aDroite && COLONNES_HISTORIQUE[9].aDroite && !COLONNES_HISTORIQUE[0].aDroite && !COLONNES_HISTORIQUE[3].aDroite)
        assertEquals(listOf(6, 7, 8), COLONNES_HISTORIQUE.mapIndexedNotNull { i, c -> if (c.total) i else null })
    }

    @Test fun `le nom du fichier est sain et le totaux sont justes`() {
        assertEquals("Loois_Historique_CMC_2026-03-01_2026-03-31.xlsx", nomFichierDocument("Historique", "CMC", "2026-03-01", "2026-03-31", "xlsx"))
        assertEquals("Loois_JoursSansFacture_2026-03-01_2026-03-31.pdf", nomFichierDocument("JoursSansFacture", "", "2026-03-01", "2026-03-31", "pdf"))
        assertFalse(nomFichierDocument("Hist/orique", "C:M C", "a", "b", "xlsx").contains(Regex("[/: ]")))
        val doc = documentHistorique(listOf(piece("R-1", "recu", "2026-03-17 09:00:00", 10000.0, 10000.0, 0.0), piece("0461/2026", "facture", "2026-03-16 11:00:00", 40000.0, 8000.0, 32000.0)), "2026-03-16", "2026-03-17", "tous", "CMC", emptyList())
        assertEquals(listOf(50000.0, 18000.0, 32000.0), totauxDuDocument(doc).filterNotNull())
        assertEquals("0461/2026", doc.lignes[0][0])          // du plus ancien au plus récent
    }

    @Test fun `le fichier Excel est un vrai xlsx relu avec ses valeurs, ses dates et ses totaux`() {
        val doc = documentHistorique(listOf(piece("R-1", "recu", "2026-03-17 09:00:00", 10000.0, 10000.0, 0.0), piece("0461/2026", "facture", "2026-03-16 11:00:00", 40000.0, 8000.0, 32000.0, regle = false)), "2026-03-16", "2026-03-17", "tous", "CMC", listOf("2026-03-16"))
        val octets = ExportXlsx.construire(doc, "Historique")
        val fichiers = mutableMapOf<String, String>()
        ZipInputStream(ByteArrayInputStream(octets)).use { z -> generateSequence { z.nextEntry }.forEach { fichiers[it.name] = z.readBytes().toString(Charsets.UTF_8) } }
        assertTrue(fichiers.keys.containsAll(listOf("[Content_Types].xml", "xl/workbook.xml", "xl/styles.xml", "xl/worksheets/sheet1.xml", "_rels/.rels", "xl/_rels/workbook.xml.rels")))
        fichiers.values.forEach { xml -> javax.xml.parsers.DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(ByteArrayInputStream(xml.toByteArray())) }      // XML bien formé (règle : on relit ce qu'on fabrique)
        val feuille = fichiers.getValue("xl/worksheets/sheet1.xml")
        assertTrue(feuille.contains("Pour (client preneur en charge)") && feuille.contains("Lecture incomplète"))
        assertTrue(feuille.contains("<v>40000</v>") && feuille.contains("<v>50000</v>") && feuille.contains("Total — 2 ligne(s)"))      // montant, total
        assertTrue(feuille.contains("<v>${ExportXlsx.serie(LocalDateTime.of(2026, 3, 16, 11, 0, 0))}</v>"))                              // date en vraie valeur
        assertEquals("A", ExportXlsx.lettre(0)); assertEquals("Z", ExportXlsx.lettre(25)); assertEquals("AA", ExportXlsx.lettre(26))
        assertEquals(46097.0, ExportXlsx.serie(d("2026-03-16")), 0.0)         // 16/03/2026 = 46097 pour Excel
    }

    @Test fun `la mise en page du PDF - pages, largeurs et ligne de totaux`() {
        // PdfDocument est natif : Robolectric ne le simule pas, la fabrication réelle du PDF est donc essayée sur un vrai téléphone ; ici on contrôle la mise en page.
        assertEquals(1, ExportPdf.nombreDePages(0, false, false))
        assertEquals(1, ExportPdf.nombreDePages(20, false, true))
        assertTrue(ExportPdf.nombreDePages(90, false, true) >= 2)
        val (p1, p2) = ExportPdf.lignesParPage(false)
        assertTrue(p1 in 20..40 && p2 > p1)                                                       // la première page porte le titre : un peu moins de lignes
        assertEquals(1 + Math.ceil((p1 + 5 - p1).toDouble() / p2).toInt(), ExportPdf.nombreDePages(p1 + 4, false, true))      // les totaux comptent pour une ligne
        val largeurs = ExportPdf.largeursColonnes(COLONNES_HISTORIQUE)
        assertEquals(842f - 56f, largeurs.sum(), 0.5f)                                            // le tableau remplit la largeur de la page A4 paysage
        assertTrue(largeurs[1] > largeurs[5])                                                     // « Patient » plus large que « Réglé »
    }

    @Test fun `lecture des reponses de SAWALI`() {
        val j = JSONObject("""{"nombre":1,"jours_coupes":["2026-03-17"],"pieces":[{"reference":"0461/2026","nature":"facture","date_heure":"2026-03-17 11:00:00","patient":"P","dossier":"D","regle":true,"montant":40000,"part_assure":8000,"part_assureur":32000,"ppc":80,"preneur":"ASSURANCE","caissier":"X"}]}""")
        val (pieces, coupes, n) = lirePiecesTranche(j)
        assertEquals(1, n); assertEquals(listOf("2026-03-17"), coupes); assertEquals("facture", pieces[0].nature); assertEquals(32000.0, pieces[0].partAssureur, 0.0)
        val c = lireComptesJours(JSONObject("""{"jours":[{"date":"2026-03-17","nombre":3},{"date":"2026-03-18","nombre":0}]}"""))
        assertEquals(mapOf(d("2026-03-17") to 3, d("2026-03-18") to 0), c)
        // la procédure de mise à jour des jours sans reçus est complète (5 étapes, renvoie à la ressaisie de SAWALI)
        assertEquals(5, PROCEDURE_JOURS_SANS_RECUS.size); assertTrue(PROCEDURE_JOURS_SANS_RECUS[1].contains("Ressaisie des reçus"))
    }
}

class ReimpressionRecuTest {
    private fun piece(ref: String, patient: String, dossier: String, date: String) = PieceCaisse(ref, if (ref.contains("/")) "facture" else "recu", date, patient, dossier, true, 1000.0, 0.0, 0.0, 0.0, "", "TASSEMBH")

    @org.junit.Test
    fun filtreSansAccentsNiMajusculesEtTousLesMots() {
        val l = listOf(piece("R-0003", "Awa BADINI", "D-12", "2026-11-26 10:15:00"), piece("0461/2026", "Paul KABORÉ", "D-99", "2026-11-27 11:00:00"))
        org.junit.Assert.assertEquals(listOf("R-0003"), filtrerPieces(l, "badini awa").map { it.reference })
        org.junit.Assert.assertEquals(listOf("0461/2026"), filtrerPieces(l, "kabore").map { it.reference })
        org.junit.Assert.assertEquals(listOf("0461/2026"), filtrerPieces(l, "D-99").map { it.reference })
        org.junit.Assert.assertEquals(listOf("0461/2026", "R-0003"), filtrerPieces(l, "").map { it.reference })
        org.junit.Assert.assertTrue(filtrerPieces(l, "inconnu").isEmpty())
    }

    @org.junit.Test
    fun nomDeFichierSansCaracteresInterdits() {
        org.junit.Assert.assertEquals("Recu_0461-2026_2026-11-27.pdf", nomFichierRecu("0461/2026", "2026-11-27 11:00:00"))
        org.junit.Assert.assertEquals("Recu_R-0003_2026-11-26.pdf", nomFichierRecu("R-0003", "2026-11-26"))
    }

    @Test fun une_valeur_illisible_n_est_pas_un_jour_non_lu() {
        // lot M22.3 : SAWALI nomme la valeur trop grande ; elle est dite « Valeur illisible », jamais « NON LU », et jamais deux fois
        val valeur = "part assureur de la pièce 0715/2026 du 27/04/2026 (valeur trop grande dans la base du client : comptée 0)"
        val j = JSONObject().put("valeurs_illisibles", org.json.JSONArray().put(valeur))
        assertEquals(listOf(valeur), lireIllisibles(j))
        assertEquals(emptyList<String>(), lireIllisibles(JSONObject()))                 // ancienne réponse de SAWALI : rien
        assertEquals(listOf("NON LU : 12/03/2026 (délai dépassé)", "Valeur illisible : $valeur"),
            mentionsDeLecture(listOf("12/03/2026 (délai dépassé)", valeur), listOf(valeur, valeur)))
        assertEquals(listOf("NON LU : 12/03/2026"), mentionsDeLecture(listOf("12/03/2026"), emptyList()))
    }
}

/** Lot M22.5 — reprise d'une préparation interrompue. */
class ReprisePreparationTest {
    @org.junit.Test fun seules_les_erreurs_passageres_sont_reessayees() {
        for (code in listOf(408, 429, 500, 502, 503)) org.junit.Assert.assertTrue(erreurPassagere(code))
        for (code in listOf(400, 401, 403, 404, 409, 422)) org.junit.Assert.assertFalse(erreurPassagere(code))
    }
}
