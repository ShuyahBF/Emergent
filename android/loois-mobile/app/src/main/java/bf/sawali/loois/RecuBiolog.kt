package bf.sawali.loois

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.util.Locale

// Lot M21 — REÇU AU FORMAT BIOLOG (administrateur) : portage fidèle de « RecuCaissePdf.cs » de Loois Windows (16/12/2026, calé sur « Reçu client n° R-201916451.pdf » fourni par le propriétaire : « exactement pareil »).
// Chaque bloc est à la position relevée sur le modèle (en points, A5 portrait) : en-tête de la clinique, dossier, cadre « RECU CAISSE », patient, phrase « Nous avons reçu en… », date, caisse et caissier, lignes par domaine.
// Différences assumées : le LOGO n'est pas repris (champ image, que le service SQL à distance ne transmet pas) et le QR code de Biolog non plus (signature propre à Biolog).

/** Données du reçu lues par SAWALI en plus du détail (`/api/android/caisse/recu/biolog`) ; tout champ peut être vide. */
data class DonneesBiolog(val nomClinique: String, val adresse: String, val telephone: String, val email: String, val pays: String,
                         val dossier: String, val regle: Boolean?, val codePatient: String, val nomPatient: String, val typePaiement: String, val validiteJours: Int,
                         /** Lot M22 : table AutresParamètresDOC de Biolog (en-tête à droite du logo, signataire du laboratoire, signature du DG des factures d'hospitalisation). */
                         val ligne1: String = "", val ligne2: String = "", val signLabo: String = "", val signDg: String = "")

fun lireDonneesBiolog(j: JSONObject): DonneesBiolog {
    val e = j.optJSONObject("entete") ?: JSONObject()
    return DonneesBiolog(e.optString("nom"), e.optString("adresse"), e.optString("telephone"), e.optString("email"), e.optString("pays"),
        j.optString("dossier"), if (j.has("regle") && !j.isNull("regle")) j.optBoolean("regle") else null, j.optString("code_patient"), j.optString("nom_patient"), j.optString("type_paiement"), j.optInt("validite_jours"),
        (j.optJSONObject("doc") ?: JSONObject()).optString("ligne1"), (j.optJSONObject("doc") ?: JSONObject()).optString("ligne2"),
        (j.optJSONObject("doc") ?: JSONObject()).optString("sign_labo"), (j.optJSONObject("doc") ?: JSONObject()).optString("sign_dg"))
}

/** Montant en toutes lettres, en français (portage de ConsultationRecuLogique.EnLettres) : 27000 → « vingt-sept mille », 80 → « quatre-vingts », 5400 → « cinq mille quatre cents ». */
object EnLettres {
    private val petits = listOf("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize")
    private val dizaines = listOf("", "", "vingt", "trente", "quarante", "cinquante", "soixante")

    private fun moinsDeCent(n: Int, fin: Boolean): String {
        if (n < 17) return petits[n]
        if (n < 20) return "dix-" + petits[n - 10]
        if (n < 70) { val d = dizaines[n / 10]; val u = n % 10; return if (u == 0) d else if (u == 1) "$d et un" else d + "-" + petits[u] }
        if (n < 80) return if (n == 71) "soixante et onze" else "soixante-" + moinsDeCent(n - 60, false)
        if (n == 80) return if (fin) "quatre-vingts" else "quatre-vingt"
        return "quatre-vingt-" + moinsDeCent(n - 80, fin)
    }

    private fun moinsDeMille(n: Int, fin: Boolean): String {
        val c = n / 100; val reste = n % 100
        val sb = StringBuilder()
        if (c >= 1) sb.append(if (c == 1) "cent" else petits[c] + " cent" + (if (reste == 0 && fin) "s" else ""))
        if (reste > 0) { if (sb.isNotEmpty()) sb.append(' '); sb.append(moinsDeCent(reste, fin)) }
        return if (sb.isEmpty()) "zéro" else sb.toString()
    }

    fun convertir(n: Long): String {
        if (n < 0) return "moins " + convertir(-n)
        if (n == 0L) return "zéro"
        val parties = mutableListOf<String>()
        val milliards = (n / 1_000_000_000).toInt(); val millions = (n / 1_000_000 % 1000).toInt(); val milliers = (n / 1000 % 1000).toInt(); val reste = (n % 1000).toInt()
        if (milliards > 0) parties += moinsDeMille(milliards, false) + (if (milliards > 1) " milliards" else " milliard")
        if (millions > 0) parties += moinsDeMille(millions, false) + (if (millions > 1) " millions" else " million")
        if (milliers > 0) parties += if (milliers == 1) "mille" else moinsDeMille(milliers, false) + " mille"
        if (reste > 0) parties += moinsDeMille(reste, true)
        return parties.joinToString(" ")
    }
}

object RecuBiologPdf {
    private const val PAGE_L = 419.53f; private const val PAGE_H = 595.28f          // A5 portrait en points (même format que le modèle)
    private const val BORD_G = 14f; private const val BORD_D = 406f
    private val jours = listOf("Dimanche", "Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi")
    private val mois = listOf("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre")
    private val moisCourts = listOf("Janv", "Févr", "Mars", "Avr", "Mai", "Juin", "Juil", "Août", "Sept", "Oct", "Nov", "Déc")

    private fun jourSemaine(d: LocalDate) = jours[d.dayOfWeek.value % 7]                                   // lundi = 1 … dimanche = 7 → dimanche = 0
    fun dateLongue(d: LocalDate) = "${jourSemaine(d)} ${d.dayOfMonth} ${mois[d.monthValue - 1]} ${d.year}"     // « Mercredi 12 Juin 2019 »
    fun dateCourte(d: LocalDate) = "${jourSemaine(d).take(3)} ${d.dayOfMonth} ${moisCourts[d.monthValue - 1]} ${d.year}"   // « Mar 1 Juil 2025 »

    /** Séparateur de milliers (espace) : 132413 → « 132 413 ». */
    fun milliers(v: Double): String { val n = Math.round(v); return String.format(Locale.FRANCE, "%,d", n).replace('\u202f', ' ').replace('\u00a0', ' ') }
    private fun espace(valeur: String): String { val t = valeur.trim(); return if (t.length > 3 && t.all { it.isDigit() }) milliers(t.toDouble()) else t }

    /** « Nous avons reçu en espèces la somme de VINGT HUIT MILLE HUIT CENTS FCFA. » — mode de paiement du premier règlement (espèces par défaut). */
    fun phraseRecu(typePaiement: String, partAssure: Double): String {
        val t = typePaiement.trim()
        val mode = if (t.isEmpty() || t.uppercase(Locale.FRANCE).startsWith("ESP")) "espèces" else t.lowercase(Locale.FRANCE)
        return "Nous avons reçu en $mode la somme de ${EnLettres.convertir(Math.round(partAssure)).replace('-', ' ').uppercase(Locale.FRANCE)} FCFA."
    }

    /** Date limite de validité : date du reçu + durée, jusqu'à 23:59:59 (null si pas de date ou durée nulle). */
    fun valableJusquAu(dateVente: LocalDate?, validiteJours: Int): LocalDateTime? =
        if (dateVente != null && validiteJours > 0) dateVente.plusDays(validiteJours.toLong()).atTime(LocalTime.of(23, 59, 59)) else null

    private fun police(taille: Float, gras: Boolean, italique: Boolean) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = taille; color = 0xFF000000.toInt()
        typeface = Typeface.create(Typeface.SANS_SERIF, when { gras && italique -> Typeface.BOLD_ITALIC; gras -> Typeface.BOLD; italique -> Typeface.ITALIC; else -> Typeface.NORMAL })
    }
    private fun N(t: Float) = police(t, false, false); private fun G(t: Float) = police(t, true, false); private fun I(t: Float) = police(t, false, true); private fun GI(t: Float) = police(t, true, true)

    private class Element(val page: Int, val y: Float, val groupe: Int, val ligne: LigneRecu?, val numero: Int)

    fun construire(d: DetailRecu, b: DonneesBiolog, dossierListe: String, imprimeLe: LocalDateTime, logo: ByteArray? = null): ByteArray {
        val r = d.recu
        val dateRecu: LocalDate? = try { LocalDate.parse(r.dateVente) } catch (e: Exception) { null }
        val dossier = b.dossier.ifBlank { dossierListe }
        val nomPatient = b.nomPatient.ifBlank { r.patient }
        val trait = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF000000.toInt(); strokeWidth = 0.6f; style = Paint.Style.STROKE }
        val plein = Paint().apply { color = 0xFF000000.toInt(); style = Paint.Style.FILL }

        // ---- mise en pages : lignes regroupées par domaine, dans l'ordre du reçu ; une page de suite si la première est pleine ----
        val hautGroupe = 29.4f; val hautLigne = 13.5f; val apresGroupe = 14f
        val groupes = mutableListOf<Pair<String, MutableList<LigneRecu>>>()
        for (l in d.lignes) {
            val dom = l.domaine.trim()
            if (groupes.isEmpty() || !groupes.last().first.equals(dom, ignoreCase = true)) groupes += dom to mutableListOf()
            groupes.last().second += l
        }
        val plan = mutableListOf<Element>()
        var pageCourante = 0; var yCourant = 323.3f; val basPage = PAGE_H - 30
        for ((gi, g) in groupes.withIndex()) {
            if (yCourant + hautGroupe + hautLigne > basPage) { pageCourante++; yCourant = 40f }
            plan += Element(pageCourante, yCourant, gi, null, 0); yCourant += hautGroupe
            var numero = 0
            for (l in g.second) {
                if (yCourant + hautLigne > basPage) { pageCourante++; yCourant = 40f; plan += Element(pageCourante, yCourant, gi, null, 0); yCourant += hautGroupe }
                plan += Element(pageCourante, yCourant, gi, l, ++numero); yCourant += hautLigne
            }
            yCourant += apresGroupe
        }
        val nbPages = pageCourante + 1
        // M22.1 : logo de la clinique (table AutresParamètresDOC), décodé une seule fois ; illisible = reçu imprimé sans logo
        val imageLogo = logo?.let { try { android.graphics.BitmapFactory.decodeByteArray(it, 0, it.size) } catch (e: Exception) { null } }
        val doc = PdfDocument()
        val hhmm = DateTimeFormatter.ofPattern("HH:mm", Locale.FRANCE)

        for (p in 0 until nbPages) {
            val page = doc.startPage(PdfDocument.PageInfo.Builder(420, 595, p + 1).create())
            val c: Canvas = page.canvas
            // Texte positionné par son HAUT (comme dans le modèle) : la ligne de base est décalée de la hauteur de la police
            fun T(t: String, f: Paint, x: Float, y: Float) { c.drawText(t, x, y - f.ascent(), f) }
            fun TD(t: String, f: Paint, xDroit: Float, y: Float) { c.drawText(t, xDroit - f.measureText(t), y - f.ascent(), f) }
            fun TC(t: String, f: Paint, x0: Float, x1: Float, y: Float) { c.drawText(t, (x0 + x1) / 2f - f.measureText(t) / 2f, y - f.ascent(), f) }
            fun tronquer(t: String, f: Paint, largeur: Float): String { var s = t; if (f.measureText(s) <= largeur) return s; while (s.length > 1 && f.measureText("$s…") > largeur) s = s.dropLast(1); return "$s…" }
            fun rect(x: Float, y: Float, w: Float, h: Float) = c.drawRect(x, y, x + w, y + h, trait)

            // Date et heure d'impression, numéro de page (toutes les pages)
            TD(dateCourte(imprimeLe.toLocalDate()), I(8f), 369.6f, 18.2f); TD(imprimeLe.format(hhmm), I(8f), 402.1f, 18.2f)
            TD("${p + 1}/$nbPages", I(8f), 402.5f, 33.8f)

            if (p == 0) {
                // ---- nom et adresse de la clinique (le logo du modèle n'est pas repris) ----
                // Logo tenu dans le cadre 98 × 87 du modèle (en haut à gauche), proportions gardées, comme RecuCaissePdf.cs de Loois Windows
                imageLogo?.let { im ->
                    val echelle = minOf(98f / im.width, 87f / im.height)
                    c.drawBitmap(im, null, android.graphics.RectF(15f, 18f, 15f + im.width * echelle, 18f + im.height * echelle), Paint(Paint.FILTER_BITMAP_FLAG))
                }
                // M22 : « Ligne1 » (grands caractères) et « Ligne2 » de AutresParamètresDOC remplacent le nom de la clinique quand ils sont renseignés
                T(tronquer(b.ligne1.ifBlank { b.nomClinique.ifBlank { "CLINIQUE" } }, G(14f), 190f), G(14f), 119.8f, 18.6f)
                if (b.ligne2.isNotBlank()) T(tronquer(b.ligne2, G(9f), 230f), G(9f), 119.8f, 38.5f)
                var yAdresse = 52.9f
                fun ligneAdresse(etiquette: String, valeur: String, italique: Boolean) {
                    if (valeur.isBlank()) return
                    T(etiquette, N(8f), 119.8f, yAdresse)
                    val f = if (italique) I(8f) else N(8f)
                    T(tronquer(valeur.trim(), f, 230f), f, 119.8f + N(8f).measureText(etiquette), yAdresse)
                    yAdresse += 9.05f
                }
                ligneAdresse("", b.adresse, false); ligneAdresse("Tel: ", b.telephone, true); ligneAdresse("E-mail: ", b.email, false); ligneAdresse("", b.pays, false)

                // ---- dossier, cadre « RECU CAISSE » et montant ----
                T("Dossier:", N(8f), 251.2f, 102.9f); T(espace(dossier), G(12f), 287.8f, 100.4f)
                rect(247.5f, 116.5f, 158.5f, 52.5f)
                c.drawLine(262f, 136.3f, 406f, 136.3f, trait)
                T("RECU CAISSE", GI(10f), 260.3f, 122.4f)
                T(r.reference, G(9f), 336.3f, 124.4f)
                TD(milliers(r.partAssure) + " FCFA", G(20f), 397.7f, 141.6f)
                valableJusquAu(dateRecu, b.validiteJours)?.let { limite ->
                    T("Reçu Valable jusqu'au:", G(9f), 249.5f, 172.9f)
                    T(limite.format(DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss", Locale.FRANCE)), G(9f), 286.8f, 189.6f)
                }

                // ---- patient, phrase du montant, date, caisse et caissier ----
                T("Mr/Mme/Mlle", N(8f), 55.3f, 203.7f)
                TD(b.codePatient, G(11f), 57.5f, 220.7f)
                c.drawLine(60f, 218.5f, 60f, 235f, trait)
                T(tronquer(nomPatient.uppercase(Locale.FRANCE), G(11f), 340f), G(11f), 61.8f, 220.7f)
                T("ID Patient", I(6f), 27.6f, 237.2f)
                var yPhrase = 238.1f; var ligne = ""
                for (mot in phraseRecu(b.typePaiement, r.partAssure).split(' ')) {
                    val essai = if (ligne.isEmpty()) mot else "$ligne $mot"
                    if (N(11f).measureText(essai) > 340f && ligne.isNotEmpty()) { T(ligne, N(11f), 62.3f, yPhrase); yPhrase += 12.4f; ligne = mot } else ligne = essai
                }
                if (ligne.isNotEmpty()) T(ligne, N(11f), 62.3f, yPhrase)
                rect(28.3f, 268.6f, 115f, 19.2f)                                                    // cadre vide du modèle (cachet / visa)
                dateRecu?.let { T("ce jour  " + dateLongue(it), I(10f), 192.2f, 270.6f) }
                T("Pour élément(s) suivant(s):", I(9f), 17.1f, 292.2f)
                T("Caisse", N(10f), 145.4f, 287.4f)
                T(r.caissier.uppercase(Locale.FRANCE), G(10f), 238.1f, 288.6f)
                c.drawLine(BORD_G, 308f, BORD_D, 308f, trait)
            }

            // ---- lignes du reçu de cette page ----
            val x = floatArrayOf(43f, 246f, 273.5f, 318f, 366f, 404.5f)          // bords des colonnes Description | Qté | Prix Unit. | Ss-Total | % Rem.
            val delaPage = plan.withIndex().filter { it.value.page == p }
            for ((idx, e) in delaPage.map { it.index to it.value }) {
                val ligneRecu = e.ligne
                if (ligneRecu == null) {
                    c.drawRect(15f, e.y + 2.2f, 15f + 4.2f, e.y + 2.2f + 4.2f, plein)
                    T(tronquer(groupes[e.groupe].first.uppercase(Locale.FRANCE), G(7f), 180f), G(7f), 24.7f, e.y - 0.6f)
                    if (e.groupe == 0) T("Reçu valable une seule fois.", G(7f), 212.5f, e.y + 1.8f)
                    val yT = e.y + 13.4f
                    rect(x[0], yT, x[5] - x[0], 13f)
                    for (k in 1..4) c.drawLine(x[k], yT, x[k], yT + 13f, trait)
                    T("Description", G(7f), x[0] + 2.7f, yT + 1.8f)
                    val titres = listOf("Qté", "Prix Unit.", "Ss-Total", "% Rem.")
                    for (k in 0..3) TC(titres[k], G(7f), x[k + 1], x[k + 2], yT + 1.8f)
                    continue
                }
                TD(e.numero.toString(), N(7f), 40f, e.y + 0.4f)
                T(tronquer(ligneRecu.designation, N(8f), x[1] - x[0] - 6f), N(8f), 45.7f, e.y - 0.6f)
                TD(String.format(Locale.FRANCE, "%.2f", ligneRecu.quantite).trimEnd('0').trimEnd(','), N(8f), 271.1f, e.y - 0.6f)
                TD(milliers(ligneRecu.prixUnitaire), N(8f), 313.8f, e.y - 0.6f)
                TD(milliers(ligneRecu.quantite * ligneRecu.prixUnitaire), N(8f), 362.1f, e.y - 0.6f)
                // Trait pleine largeur sous la DERNIÈRE ligne du groupe (ou de la page)
                val suivant = plan.getOrNull(plan.indexOf(e) + 1)
                if (suivant == null || suivant.ligne == null || suivant.page != p) c.drawLine(BORD_G, e.y + 12.8f, BORD_D, e.y + 12.8f, trait)
            }
            // M22 : signature du DG sous la dernière ligne des FACTURES d'hospitalisation (n°/année), d'après AutresParamètresDOC (« SignDG »)
            if (p == nbPages - 1 && r.reference.contains("/") && b.signDg.isNotBlank()) {
                val ySign = minOf(yCourant + 6f, PAGE_H - 70f)
                T("Le Directeur Général", N(9f), 260f, ySign)
                T(tronquer(b.signDg, G(9f), 150f), G(9f), 260f, ySign + 26f)
            }
            doc.finishPage(page)
        }
        val sortie = ByteArrayOutputStream()
        doc.writeTo(sortie)                      // writeTo ferme déjà le document : pas de close() ensuite
        return sortie.toByteArray()
    }
}

/** Nom du fichier du reçu au format Biolog : « Recu_Biolog_R-0003_2026-11-26.pdf ». */
fun nomFichierRecuBiolog(reference: String, dateIso: String): String = nomFichierRecu(reference, dateIso).replaceFirst("Recu_", "Recu_Biolog_")
