package bf.sawali.loois

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

// ================================================================================================================ lot M17 : documents de caisse sur une période (SAWALI lot 582)
// Même fonction que l'historique des reçus de Loois Windows (17/12/2026) : reçus de caisse ET factures d'hospitalisation d'une période, avec les colonnes du tableau de Loois,
// et la liste des « jours sans facture ». Le document (Excel ou PDF, au choix) est FABRIQUÉ SUR LE TÉLÉPHONE puis enregistré tout seul dans le dossier « Téléchargements / Loois »
// de l'appareil (téléphone, tablette ou ordinateur Windows qui fait tourner l'application). Rien n'est envoyé ailleurs : le fichier ne passe jamais par un serveur.

// ---------------------------------------------------------------------------------------------------------------- modèles
/** Une pièce de l'historique : reçu de caisse (« R-… ») ou facture d'hospitalisation (« numéro/année »). */
data class PieceCaisse(val reference: String, val nature: String, val dateHeure: String, val patient: String, val dossier: String, val regle: Boolean, val montant: Double,
                       val partAssure: Double, val partAssureur: Double, val ppc: Double, val preneur: String, val caissier: String,
                       /** Lot M22.4 : n° du patient (colonne « Matricule » de VenteClinique) ; vide si le serveur ne l'envoie pas encore. */
                       val matricule: String = "")

/** Un jour de la période où AUCUNE pièce (ni reçu ni facture) n'a été trouvée, avec la longueur du trou et les jours voisins qui ont des pièces. */
data class JourSansPiece(val jour: LocalDate, val joursDeSuite: Int, val derniereAvant: LocalDate?, val premiereApres: LocalDate?)

enum class TypeColonne { TEXTE, ENTIER, NOMBRE, DATE_HEURE, DATE }

/** Colonne d'un document : titre, type, largeur (en caractères) ; les colonnes `total` sont additionnées dans la ligne de totaux (règle 25 : montants et quantités seulement). */
data class ColonneDoc(val titre: String, val type: TypeColonne, val largeur: Int, val total: Boolean = false) {
    val aDroite get() = type == TypeColonne.ENTIER || type == TypeColonne.NOMBRE      // règle 3 : nombres alignés à droite, en-tête compris
}

/** Un document prêt à fabriquer : titre, ligne d'information, colonnes, lignes (valeurs typées) et avertissement éventuel (lecture partielle). */
data class DocumentCaisse(val titre: String, val info: String, val colonnes: List<ColonneDoc>, val lignes: List<List<Any?>>, val avertissement: String = "")

/** Dernier fichier généré : nom, endroit lisible par l'utilisateur et (Android 10 et plus) adresse pour l'ouvrir. */
data class FichierGenere(val nom: String, val endroit: String, val uri: String?, val mime: String, val lignes: Int)

/** État de l'écran « Documents de caisse » (période, choix, avancement, dernier fichier). */
data class DocumentsUi(
    val debut: String = decalerJour(aujourdhui(), -6),
    val fin: String = aujourdhui(),
    val nature: String = "tous",                       // tous / recus / factures
    val format: String = "xlsx",                       // xlsx / pdf
    val progression: String = "",                      // « Lecture 2 / 5… »
    val dernier: FichierGenere? = null,
    val avertissement: String = "",
    val methode: String = "fin",                       // lot M19 : « fin » = SAWALI prépare tout, le téléphone récupère à la fin ; « page » = le téléphone lit page par page (tranches)
    val critere: String = "",                          // lot M19 : recherche d'un reçu à réimprimer (n° de reçu, patient, dossier)
    val trouvees: List<PieceCaisse> = emptyList(),
    val selectionPiece: String = "",                   // lot M19.2 : référence de la ligne sélectionnée (un toucher sélectionne, un double toucher ou un appui long ouvre)
    val apercu: DetailRecu? = null,                    // reçu / facture affiché (fenêtre) AVANT impression : on choisit dans la liste, on regarde, puis on imprime
    val apercuPiece: PieceCaisse? = null,
    val recuImprime: FichierGenere? = null,            // dernier reçu réimprimé (PDF)
    val recuCache: String = "",                        // copie du PDF dans le cache (partage par Android)
    val erreur: String = "",                           // lot M17.2 : motif PERSISTANT d'un arrêt (le message passager disparaissait en quelques secondes)
    val procedureVue: Boolean = false,                 // la procédure de mise à jour des jours sans reçus est montrée à la fin d'une génération
    val maxHistorique: Int = JOURS_PAR_DEFAUT,         // lot M17.1 : durée maximale d'un historique, réglée dans les Paramètres de l'application
    val maxSansFacture: Int = JOURS_PAR_DEFAUT,        // durée maximale des jours sans facture
)

// ---------------------------------------------------------------------------------------------------------------- logique pure (testée)
const val JOURS_PAR_DEFAUT = 366             // période maximale par défaut (un an) : réglable dans Paramètres → Documents de caisse
const val JOURS_MIN_REGLABLE = 7             // plancher du réglage
const val JOURS_MAX_REGLABLE = 366           // plafond du réglage (une année entière : au-delà, plusieurs documents)
const val TRANCHE_PIECES = 7
const val TRANCHE_COMPTES = 15

private val FR = Locale.FRANCE
private val FORMAT_DATE_HEURE = DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss", FR)
private val FORMAT_DATE_COURT = DateTimeFormatter.ofPattern("dd/MM/yyyy", FR)

/** Découpe [debut ; fin] en tranches de `taille` jours au plus (premier jour inclus, dernier inclus). */
fun tranchesDePeriode(debut: LocalDate, fin: LocalDate, taille: Int): List<Pair<LocalDate, LocalDate>> {
    val sortie = mutableListOf<Pair<LocalDate, LocalDate>>()
    var d = debut
    while (!d.isAfter(fin)) {
        val f = minOf(d.plusDays(taille - 1L), fin)
        sortie += d to f
        d = f.plusDays(1)
    }
    return sortie
}

/** Vérifie la période choisie ; rend le message à afficher si elle est refusée, null si elle est bonne. */
fun refusPeriode(debut: String, fin: String, joursMax: Int): String? {
    val d = try { LocalDate.parse(debut) } catch (e: Exception) { return "Date de début invalide." }
    val f = try { LocalDate.parse(fin) } catch (e: Exception) { return "Date de fin invalide." }
    if (f.isBefore(d)) return "La date de fin précède la date de début."
    val jours = ChronoUnit.DAYS.between(d, f) + 1
    if (jours > joursMax) return "Période trop longue : $joursMax jours au plus (vous avez choisi $jours jours). Générez plusieurs documents."
    return null
}

/**
 * Jours de la période sans AUCUNE pièce (même règle que Loois : HistoriqueRecusLogique.JoursSansPiece). Les jours à venir ne comptent pas.
 * `comptes` = nombre de pièces de chaque jour lu. Un jour absent de `comptes` n'a pas été lu : il n'est jamais déclaré « sans pièce ».
 */
fun joursSansPiece(comptes: Map<LocalDate, Int>, debut: LocalDate, fin: LocalDate, aujourdHui: LocalDate): List<JourSansPiece> {
    val dernier = if (fin.isBefore(aujourdHui)) fin else aujourdHui
    val sortie = mutableListOf<JourSansPiece>()
    if (dernier.isBefore(debut)) return sortie
    val trou = mutableListOf<LocalDate>()
    fun fermer() {
        if (trou.isEmpty()) return
        val avant = comptes.filter { it.value > 0 && it.key.isBefore(trou.first()) }.keys.maxOrNull()
        val apres = comptes.filter { it.value > 0 && it.key.isAfter(trou.last()) }.keys.minOrNull()
        trou.forEach { sortie += JourSansPiece(it, trou.size, avant, apres) }
        trou.clear()
    }
    var jour = debut
    while (!jour.isAfter(dernier)) {
        val n = comptes[jour]
        if (n == null) fermer()                         // jour non lu : on ne conclut rien
        else if (n > 0) fermer()
        else trou += jour
        jour = jour.plusDays(1)
    }
    fermer()
    return sortie
}

/** Nom du jour en français avec majuscule (« Mercredi »). */
fun nomDuJour(j: LocalDate): String = j.dayOfWeek.getDisplayName(java.time.format.TextStyle.FULL, FR).replaceFirstChar { it.uppercase() }

/** Colonnes de l'historique : celles du tableau de Loois Windows (Référence, Patient, N° Dossier, Date/Heure, Réglé, Montant, Part Assuré, Part Assureur, % PEC, Pour, Caissier),
 *  plus « ID Patient » (Matricule de VenteClinique) juste après le n° de dossier (demande du propriétaire, 29/12/2026, lot M22.4). */
val COLONNES_HISTORIQUE = listOf(
    ColonneDoc("Référence", TypeColonne.TEXTE, 16), ColonneDoc("Patient", TypeColonne.TEXTE, 30), ColonneDoc("N° Dossier", TypeColonne.TEXTE, 12), ColonneDoc("ID Patient", TypeColonne.TEXTE, 12),
    ColonneDoc("Date/Heure", TypeColonne.DATE_HEURE, 19), ColonneDoc("Réglé", TypeColonne.TEXTE, 7),
    ColonneDoc("Montant", TypeColonne.ENTIER, 13, true), ColonneDoc("Part Assuré", TypeColonne.ENTIER, 13, true), ColonneDoc("Part Assureur", TypeColonne.ENTIER, 13, true),
    ColonneDoc("% PEC", TypeColonne.NOMBRE, 7), ColonneDoc("Pour (client preneur en charge)", TypeColonne.TEXTE, 28), ColonneDoc("Caissier", TypeColonne.TEXTE, 14),
)

/** Colonnes des jours sans facture (mêmes titres que l'export de Loois Windows, les dates voisines sont des jours). */
val COLONNES_JOURS_SANS_FACTURE = listOf(
    ColonneDoc("Date", TypeColonne.DATE, 14), ColonneDoc("Jour", TypeColonne.TEXTE, 14), ColonneDoc("Jours De Suite", TypeColonne.ENTIER, 14),
    ColonneDoc("Dernier Jour Avec Pièce Avant", TypeColonne.DATE, 26), ColonneDoc("Premier Jour Avec Pièce Après", TypeColonne.DATE, 26),
)

private fun dateHeure(texte: String): LocalDateTime? = try { LocalDateTime.parse(texte.replace(' ', 'T')) } catch (e: Exception) { null }

fun ligneHistorique(p: PieceCaisse): List<Any?> = listOf(p.reference, p.patient, p.dossier, p.matricule, dateHeure(p.dateHeure) ?: p.dateHeure, if (p.regle) "Oui" else "Non",
    p.montant, p.partAssure, p.partAssureur, p.ppc, p.preneur, p.caissier)

fun documentHistorique(pieces: List<PieceCaisse>, debut: String, fin: String, nature: String, zone: String, coupes: List<String>): DocumentCaisse {
    val libelleNature = when (nature) { "recus" -> "Reçus de caisse"; "factures" -> "Factures d'hospitalisation"; else -> "Reçus et factures" }
    val triees = pieces.sortedBy { it.dateHeure }
    val avert = if (coupes.isEmpty()) "" else "Lecture incomplète : ${coupes.joinToString(" ; ")}."
    return DocumentCaisse("Historique des pièces — $libelleNature", "${if (zone.isBlank()) "" else "$zone · "}du ${jourFr(debut)} au ${jourFr(fin)} · ${triees.size} pièce(s)",
        COLONNES_HISTORIQUE, triees.map(::ligneHistorique), avert)
}

fun documentJoursSansFacture(jours: List<JourSansPiece>, debut: String, fin: String, zone: String, joursLus: Int, joursDemandes: Int): DocumentCaisse {
    val avert = if (joursLus < joursDemandes) "Seuls $joursLus jour(s) sur $joursDemandes ont pu être lus : les autres ne sont pas contrôlés." else ""
    return DocumentCaisse("Jours sans reçu ni facture", "${if (zone.isBlank()) "" else "$zone · "}du ${jourFr(debut)} au ${jourFr(fin)} · ${jours.size} jour(s) sans pièce",
        COLONNES_JOURS_SANS_FACTURE, jours.map { listOf(it.jour, nomDuJour(it.jour), it.joursDeSuite, it.derniereAvant, it.premiereApres) }, avert)
}

/** Somme de chaque colonne « total » (règle 25) ; null pour les autres colonnes. */
fun totauxDuDocument(d: DocumentCaisse): List<Double?> = d.colonnes.mapIndexed { i, c -> if (c.total) d.lignes.sumOf { (it.getOrNull(i) as? Number)?.toDouble() ?: 0.0 } else null }

/** Nom de fichier sans caractère interdit : « Loois_Historique_CMC_2026-03-01_2026-03-31.xlsx ». */
fun nomFichierDocument(type: String, zone: String, debut: String, fin: String, extension: String): String {
    val sain = { t: String -> t.replace(Regex("[^A-Za-z0-9._-]+"), "-").trim('-') }
    return listOf("Loois", sain(type), zone.takeIf { it.isNotBlank() }?.let(sain), debut, fin).filterNotNull().filter { it.isNotBlank() }.joinToString("_") + "." + extension
}

/** Texte d'une cellule pour l'affichage (PDF) : nombres avec espaces, dates en français. */
fun texteCellule(valeur: Any?, c: ColonneDoc): String = when (valeur) {
    null -> ""
    is LocalDateTime -> valeur.format(FORMAT_DATE_HEURE)
    is LocalDate -> valeur.format(FORMAT_DATE_COURT)
    is Number -> if (c.type == TypeColonne.NOMBRE) (if (valeur.toDouble() == Math.floor(valeur.toDouble())) valeur.toLong().toString() else String.format(FR, "%.1f", valeur.toDouble())) else formaterMontant(valeur.toDouble(), false)
    else -> valeur.toString()
}

// ---------------------------------------------------------------------------------------------------------------- Excel (.xlsx) fabriqué sans bibliothèque
/** Fichier Excel (xlsx) : titre, ligne d'information, en-tête figé, nombres et dates en VRAIES valeurs, ligne de totaux en bas. Aucun fichier temporaire : tout se fait en mémoire. */
object ExportXlsx {
    private fun xml(t: String) = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;").filter { it.code >= 32 || it == '\n' || it == '\t' }

    /** « A », « B »… « AA » : lettre de la colonne (index à partir de 0). */
    fun lettre(i: Int): String { var n = i; var s = ""; do { s = ('A' + n % 26) + s; n = n / 26 - 1 } while (n >= 0); return s }

    /** Numéro de série Excel d'une date (jours depuis le 30/12/1899, fraction = heure). */
    fun serie(d: LocalDateTime): Double = ChronoUnit.DAYS.between(LocalDate.of(1899, 12, 30), d.toLocalDate()) + d.toLocalTime().toSecondOfDay() / 86400.0
    fun serie(d: LocalDate): Double = ChronoUnit.DAYS.between(LocalDate.of(1899, 12, 30), d).toDouble()

    // styles : 0 normal · 1 en-tête (blanc gras sur bleu nuit) · 2 en-tête à droite · 3 entier · 4 date et heure · 5 date · 6 nombre décimal · 7 titre · 8 total (gras) · 9 total entier (gras) · 10 avertissement rouge
    private const val STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="3"><numFmt numFmtId="164" formatCode="dd/mm/yyyy\ hh:mm:ss"/><numFmt numFmtId="165" formatCode="dd/mm/yyyy"/><numFmt numFmtId="166" formatCode="0.0"/></numFmts>
<fonts count="5"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><b/><sz val="14"/><color rgb="FF0A1E3D"/><name val="Calibri"/></font><font><b/><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="10"/><color rgb="FFB91C1C"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0A1E3D"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="11">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="right" vertical="center" wrapText="1"/></xf>
<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left"/></xf>
<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="3" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0" applyFont="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""

    private fun texteCel(ref: String, s: Int, t: String) = """<c r="$ref" s="$s" t="inlineStr"><is><t xml:space="preserve">${xml(t)}</t></is></c>"""
    private fun nombreCel(ref: String, s: Int, v: Double) = """<c r="$ref" s="$s"><v>${if (v == Math.floor(v) && Math.abs(v) < 1e15) v.toLong().toString() else v.toString()}</v></c>"""

    fun construire(d: DocumentCaisse, nomFeuille: String): ByteArray {
        val sb = StringBuilder()
        var ligne = 1
        sb.append("<row r=\"$ligne\">").append(texteCel("A$ligne", 7, d.titre)).append("</row>"); ligne++
        sb.append("<row r=\"$ligne\">").append(texteCel("A$ligne", 0, d.info)).append("</row>"); ligne++
        if (d.avertissement.isNotBlank()) { sb.append("<row r=\"$ligne\">").append(texteCel("A$ligne", 10, "⚠ " + d.avertissement)).append("</row>"); ligne++ }
        val ligneEntete = ligne
        sb.append("<row r=\"$ligne\" ht=\"28\" customHeight=\"1\">")
        d.colonnes.forEachIndexed { i, c -> sb.append(texteCel("${lettre(i)}$ligne", if (c.aDroite) 2 else 1, c.titre)) }
        sb.append("</row>"); ligne++
        d.lignes.forEach { l ->
            sb.append("<row r=\"$ligne\">")
            d.colonnes.forEachIndexed { i, c ->
                val ref = "${lettre(i)}$ligne"
                when (val v = l.getOrNull(i)) {
                    null -> {}
                    is LocalDateTime -> sb.append(nombreCel(ref, 4, serie(v)))
                    is LocalDate -> sb.append(nombreCel(ref, 5, serie(v)))
                    is Number -> sb.append(nombreCel(ref, if (c.type == TypeColonne.NOMBRE) 6 else 3, v.toDouble()))
                    else -> sb.append(texteCel(ref, 0, v.toString()))
                }
            }
            sb.append("</row>"); ligne++
        }
        // ligne de totaux (règle 25) : nombre de lignes dans la première colonne, somme de chaque colonne de montants
        if (d.colonnes.any { it.total }) {
            sb.append("<row r=\"$ligne\">").append(texteCel("A$ligne", 8, "Total — ${d.lignes.size} ligne(s)"))
            totauxDuDocument(d).forEachIndexed { i, t -> if (t != null) sb.append(nombreCel("${lettre(i)}$ligne", 9, t)) }
            sb.append("</row>")
        }
        val cols = d.colonnes.mapIndexed { i, c -> """<col min="${i + 1}" max="${i + 1}" width="${c.largeur}" customWidth="1"/>""" }.joinToString("")
        val feuille = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="$ligneEntete" topLeftCell="A${ligneEntete + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>$cols</cols><sheetData>$sb</sheetData></worksheet>"""
        val nom = xml(nomFeuille.replace(Regex("[\\\\/?*\\[\\]:]"), "-").take(31).ifBlank { "Feuille1" })
        val sortie = ByteArrayOutputStream()
        ZipOutputStream(sortie).use { z ->
            fun fichier(chemin: String, contenu: String) { z.putNextEntry(ZipEntry(chemin)); z.write(contenu.toByteArray(Charsets.UTF_8)); z.closeEntry() }
            fichier("[Content_Types].xml", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>""")
            fichier("_rels/.rels", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>""")
            fichier("xl/workbook.xml", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="$nom" sheetId="1" r:id="rId1"/></sheets></workbook>""")
            fichier("xl/_rels/workbook.xml.rels", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>""")
            fichier("xl/styles.xml", STYLES)
            fichier("xl/worksheets/sheet1.xml", feuille)
        }
        return sortie.toByteArray()
    }
}

// ---------------------------------------------------------------------------------------------------------------- PDF fabriqué par Android (PdfDocument, aucune bibliothèque)
object ExportPdf {
    private const val LARGEUR = 842          // A4 paysage, en points
    private const val HAUTEUR = 595
    private const val MARGE = 28f
    private const val HAUTEUR_LIGNE = 15f
    private const val HAUTEUR_ENTETE_PAGE1 = 64f
    private const val HAUTEUR_ENTETE_SUITE = 26f
    private const val PIED = 24f

    /** Largeurs des colonnes en points : proportionnelles à `largeur`, la somme remplit la page. */
    fun largeursColonnes(colonnes: List<ColonneDoc>): List<Float> {
        val somme = colonnes.sumOf { it.largeur }.toFloat()
        val utile = LARGEUR - 2 * MARGE
        return colonnes.map { utile * it.largeur / somme }
    }

    /** Nombre de lignes de données par page : première page (avec titre) puis pages suivantes. */
    fun lignesParPage(avertissement: Boolean): Pair<Int, Int> {
        val h1 = HAUTEUR - 2 * MARGE - HAUTEUR_ENTETE_PAGE1 - (if (avertissement) 14f else 0f) - HAUTEUR_LIGNE - PIED
        val h2 = HAUTEUR - 2 * MARGE - HAUTEUR_ENTETE_SUITE - HAUTEUR_LIGNE - PIED
        return (h1 / HAUTEUR_LIGNE).toInt() to (h2 / HAUTEUR_LIGNE).toInt()
    }

    /** Nombre de pages (la ligne de totaux compte comme une ligne). */
    fun nombreDePages(nbLignes: Int, avertissement: Boolean, avecTotaux: Boolean): Int {
        val (p1, p2) = lignesParPage(avertissement)
        val total = nbLignes + if (avecTotaux) 1 else 0
        return if (total <= p1) 1 else 1 + Math.ceil((total - p1).toDouble() / p2).toInt()
    }

    private fun couper(p: Paint, texte: String, largeur: Float): String {
        if (p.measureText(texte) <= largeur) return texte
        var t = texte
        while (t.isNotEmpty() && p.measureText("$t…") > largeur) t = t.dropLast(1)
        return "$t…"
    }

    fun construire(d: DocumentCaisse, pied: String): ByteArray {
        val pdf = PdfDocument()
        val texte = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 7.5f; color = 0xFF0F172A.toInt() }
        val gras = Paint(texte).apply { typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD) }
        val blanc = Paint(gras).apply { color = 0xFFFFFFFF.toInt() }
        val titre = Paint(gras).apply { textSize = 14f; color = 0xFF0A1E3D.toInt() }
        val rouge = Paint(gras).apply { color = 0xFFB91C1C.toInt() }
        val gris = Paint(texte).apply { color = 0xFF475569.toInt(); textSize = 7f }
        val fond = Paint().apply { color = 0xFF0A1E3D.toInt() }
        val zebre = Paint().apply { color = 0xFFF1F5F9.toInt() }
        val largeurs = largeursColonnes(d.colonnes)
        val avecTotaux = d.colonnes.any { it.total }
        val totaux = totauxDuDocument(d)
        val (p1, p2) = lignesParPage(d.avertissement.isNotBlank())
        val pages = nombreDePages(d.lignes.size, d.avertissement.isNotBlank(), avecTotaux)

        // « lignes à dessiner » = données puis, à la fin, la ligne de totaux
        val total = d.lignes.size + if (avecTotaux) 1 else 0
        var indice = 0
        for (numero in 1..pages) {
            val page = pdf.startPage(PdfDocument.PageInfo.Builder(LARGEUR, HAUTEUR, numero).create())
            val c = page.canvas
            var y = MARGE
            if (numero == 1) {
                c.drawText(couper(titre, d.titre, LARGEUR - 2 * MARGE), MARGE, y + 14f, titre); y += 22f
                c.drawText(couper(gris, d.info, LARGEUR - 2 * MARGE), MARGE, y + 8f, gris); y += 14f
                if (d.avertissement.isNotBlank()) { c.drawText(couper(rouge, "⚠ " + d.avertissement, LARGEUR - 2 * MARGE), MARGE, y + 8f, rouge); y += 14f }
                y += 14f
            } else { c.drawText(couper(gris, d.titre, LARGEUR - 2 * MARGE), MARGE, y + 8f, gris); y += HAUTEUR_ENTETE_SUITE - 8f }
            // en-tête de colonnes (répété sur chaque page ; nombres à droite, en-tête compris)
            c.drawRect(MARGE, y, LARGEUR - MARGE, y + HAUTEUR_LIGNE, fond)
            var x = MARGE
            d.colonnes.forEachIndexed { i, col ->
                val t = couper(blanc, col.titre, largeurs[i] - 6f)
                if (col.aDroite) { blanc.textAlign = Paint.Align.RIGHT; c.drawText(t, x + largeurs[i] - 3f, y + 10.5f, blanc); blanc.textAlign = Paint.Align.LEFT }
                else c.drawText(t, x + 3f, y + 10.5f, blanc)
                x += largeurs[i]
            }
            y += HAUTEUR_LIGNE
            val capacite = if (numero == 1) p1 else p2
            var dessinees = 0
            while (indice < total && dessinees < capacite) {
                val estTotal = avecTotaux && indice == d.lignes.size
                if (!estTotal && indice % 2 == 1) c.drawRect(MARGE, y, LARGEUR - MARGE, y + HAUTEUR_LIGNE, zebre)
                x = MARGE
                d.colonnes.forEachIndexed { i, col ->
                    val police = if (estTotal) gras else texte
                    val t = when {
                        estTotal && i == 0 -> "Total — ${d.lignes.size} ligne(s)"
                        estTotal -> totaux[i]?.let { formaterMontant(it, false) } ?: ""
                        else -> texteCellule(d.lignes[indice].getOrNull(i), col)
                    }
                    val ct = couper(police, t, largeurs[i] - 6f)
                    if (col.aDroite) { police.textAlign = Paint.Align.RIGHT; c.drawText(ct, x + largeurs[i] - 3f, y + 10.5f, police); police.textAlign = Paint.Align.LEFT }
                    else c.drawText(ct, x + 3f, y + 10.5f, police)
                    x += largeurs[i]
                }
                y += HAUTEUR_LIGNE; indice++; dessinees++
            }
            c.drawText(couper(gris, pied, LARGEUR - 2 * MARGE - 70f), MARGE, HAUTEUR - MARGE + 6f, gris)
            gris.textAlign = Paint.Align.RIGHT; c.drawText("Page $numero / $pages", LARGEUR - MARGE, HAUTEUR - MARGE + 6f, gris); gris.textAlign = Paint.Align.LEFT
            pdf.finishPage(page)
        }
        val sortie = ByteArrayOutputStream()
        pdf.writeTo(sortie)            // writeTo ferme déjà le document : un second close() lèverait « document is closed »
        return sortie.toByteArray()
    }
}

// ---------------------------------------------------------------------------------------------------------------- enregistrement automatique dans « Téléchargements »
object FichiersTelechargement {
    const val DOSSIER = "Loois"

    /**
     * Enregistre le fichier dans « Téléchargements / Loois » SANS demander d'autorisation : Android 10 et plus passe par MediaStore (le fichier apparaît dans l'application Fichiers
     * et dans le dossier Téléchargements du téléphone, de la tablette ou de l'ordinateur Windows qui fait tourner l'application) ; Android 8 et 9 écrivent dans le dossier de l'application
     * (Android / data / bf.sawali.loois.mobile / files / Download), accessible avec l'application Fichiers.
     */
    fun enregistrer(ctx: Context, nom: String, mime: String, octets: ByteArray): FichierGenere {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val valeurs = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, nom); put(MediaStore.MediaColumns.MIME_TYPE, mime)
                put(MediaStore.MediaColumns.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/$DOSSIER"); put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val resolveur = ctx.contentResolver
            val uri = resolveur.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, valeurs) ?: throw IllegalStateException("Android a refusé de créer le fichier dans Téléchargements.")
            try {
                resolveur.openOutputStream(uri)?.use { it.write(octets) } ?: throw IllegalStateException("Impossible d'écrire le fichier.")
                resolveur.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
            } catch (e: Exception) { resolveur.delete(uri, null, null); throw e }
            return FichierGenere(nom, "Téléchargements / $DOSSIER", uri.toString(), mime, 0)
        }
        val dossier = File(ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: ctx.filesDir, DOSSIER).apply { mkdirs() }
        val fichier = File(dossier, nom).also { it.writeBytes(octets) }
        return FichierGenere(nom, fichier.parentFile?.absolutePath ?: "", null, mime, 0)
    }

    /** Ouvre le fichier avec l'application de l'utilisateur (tableur, lecteur PDF) ; faux si Android 10 n'est pas là ou si aucune application ne sait l'ouvrir. */
    fun ouvrir(ctx: Context, f: FichierGenere): Boolean {
        val uri = f.uri?.let { Uri.parse(it) } ?: return false
        return try {
            // CORRECTIF M22.2 : on ne demande PLUS « nouvelle tâche » : le lecteur s'ouvre DANS la pile de Loois mobile, donc sa flèche de retour ramène à Loois mobile
            // (avec FLAG_ACTIVITY_NEW_TASK, il s'ouvrait dans une tâche à part et la flèche renvoyait à l'application récente précédente).
            val intention = Intent(Intent.ACTION_VIEW).setDataAndType(uri, f.mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            if (ctx !is android.app.Activity) intention.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)   // seulement si le contexte n'est pas une fenêtre (sinon Android refuse de lancer)
            ctx.startActivity(intention); true
        } catch (e: Exception) { false }
    }
}

const val MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
const val MIME_PDF = "application/pdf"

/** Lecture d'une tranche de pièces renvoyée par SAWALI (`/android/caisse/pieces`). */
fun lirePiecesTranche(j: JSONObject): Triple<List<PieceCaisse>, List<String>, Int> {
    val a = j.optJSONArray("pieces")
    val pieces = (0 until (a?.length() ?: 0)).map { i ->
        val p = a!!.getJSONObject(i)
        PieceCaisse(p.optString("reference"), p.optString("nature"), p.optString("date_heure"), p.optString("patient"), p.optString("dossier"), p.optBoolean("regle"), p.optDouble("montant", 0.0),
            p.optDouble("part_assure", 0.0), p.optDouble("part_assureur", 0.0), p.optDouble("ppc", 0.0), p.optString("preneur"), p.optString("caissier"),
            p.optString("matricule"))   // lot M22.4 : n° du patient, absent des anciennes réponses (texte vide)
    }
    val coupes = j.optJSONArray("jours_coupes")?.let { c -> (0 until c.length()).map { c.getString(it) } } ?: emptyList()
    return Triple(pieces, coupes, j.optInt("nombre", pieces.size))
}

/** Lot M22.3 — valeurs numériques que le serveur du client n'a pas pu lire (trop grandes dans sa base) : SAWALI les compte 0 et les nomme (`valeurs_illisibles`). */
fun lireIllisibles(j: JSONObject): List<String> =
    j.optJSONArray("valeurs_illisibles")?.let { c -> (0 until c.length()).map { c.getString(it) } } ?: emptyList()

/** Lot M22.5 — une réponse du serveur qui mérite un nouvel essai (serveur occupé ou redémarrage) ; les refus (401, 403, 404…) sont définitifs. */
fun erreurPassagere(code: Int): Boolean = code == 408 || code == 429 || code >= 500

/** Lot M22.5 — une préparation retenue est reprenable si elle vient de la même zone et date de moins de 24 heures. */
fun preparationReprenable(p: org.json.JSONObject, zone: String, maintenant: Long): Boolean =
    p.optString("id").isNotBlank() && p.optString("zone") == zone && maintenant - p.optLong("cree") in 0 until 24L * 3600 * 1000

/**
 * Lot M22.3 — mentions affichées en rouge après une lecture : « NON LU » est réservé à ce qui n'a vraiment pas été lu (un jour, une période) ;
 * une valeur trop grande dans la base du client est dite « Valeur illisible » (sa pièce et son jour, eux, sont lus).
 * SAWALI répète ces valeurs dans les jours non lus pour les anciennes versions : elles en sont retirées ici (jamais annoncées deux fois).
 */
fun mentionsDeLecture(nonLus: List<String>, illisibles: List<String>): List<String> {
    val valeurs = illisibles.distinct()
    return nonLus.filter { it !in valeurs }.map { "NON LU : $it" } + valeurs.map { "Valeur illisible : $it" }
}

/** Lecture des comptes par jour renvoyés par SAWALI (`/android/caisse/comptes-jours`). */
fun lireComptesJours(j: JSONObject): Map<LocalDate, Int> {
    val a = j.optJSONArray("jours") ?: return emptyMap()
    return (0 until a.length()).associate { i -> val o = a.getJSONObject(i); LocalDate.parse(o.getString("date")) to o.optInt("nombre") }
}

/** Procédure de mise à jour des jours sans reçus, rappelée à la fin de chaque génération (lot SAWALI 580 « Ressaisie des reçus »). */
val PROCEDURE_JOURS_SANS_RECUS = listOf(
    "Générez le document « Jours sans facture » de la période (Excel de préférence) : la colonne « Date » liste les jours à ressaisir.",
    "Dans SAWALI (administrateur) : barre latérale → « Ressaisie des reçus » → nouvelle campagne : choisissez le client, collez les jours (colonne « Date »), saisissez les numéros WhatsApp AUTORISÉS (obligatoires) et les listes d'aide (preneurs en charge, caissiers).",
    "Envoyez le lien sécurisé de la campagne (valable 30 jours au plus) aux personnes autorisées : chacune s'identifie par un code reçu sur WhatsApp, puis ressaisit jour par jour l'en-tête de chaque reçu ou facture, avec les colonnes de l'historique (Référence d'origine, Patient, N° Dossier, Date/Heure, Réglé, Montant, Part Assuré, Part Assureur, % PEC, Pour, Caissier).",
    "Suivez l'avancement dans la campagne, marquez chaque jour « terminé » une fois la saisie vérifiée, puis exportez le résultat en Excel.",
    "Rien n'est écrit dans la base du client : les pièces ressaisies restent dans SAWALI (Loois ne les affiche pas encore). Régénérez ensuite l'historique et les jours sans facture pour suivre ce qui reste à faire.",
)

// ---------------------------------------------------------------------------------------------------------------- écran « Documents de caisse »
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EcranDocuments(e: UiEtat, vm: AppViewModel) {
    val d = e.documents
    val ctx = LocalContext.current
    val admin = e.droits?.administrateur == true
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Documents De Caisse", e.statut), { vm.retour() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Card(colors = CardDefaults.cardColors(containerColor = Color.White), border = BorderStroke(1.dp, Color(0xFFCBD5E1))) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Période", fontWeight = FontWeight.Bold, color = Couleurs.BleuNuit)
                    Row(verticalAlignment = Alignment.CenterVertically) { Text("Du", Modifier.width(30.dp)); SelecteurJour(d.debut) { vm.documentsChoix(debut = it) } }
                    Row(verticalAlignment = Alignment.CenterVertically) { Text("Au", Modifier.width(30.dp)); SelecteurJour(d.fin) { vm.documentsChoix(fin = it) } }
                    Text("Afficher", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("tous" to "Tous", "recus" to "Reçus de caisse", "factures" to "Factures d'hospitalisation").forEach { (cle, lib) ->
                            FilterChip(selected = d.nature == cle, onClick = { vm.documentsChoix(nature = cle) }, label = { Text(lib, fontSize = 12.sp) })
                        }
                    }
                    Text("Format du document", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(selected = d.format == "xlsx", onClick = { vm.documentsChoix(format = "xlsx") }, leadingIcon = { Icon(Icons.Filled.TableChart, null, Modifier.size(16.dp)) }, label = { Text("Excel (.xlsx)") })
                        FilterChip(selected = d.format == "pdf", onClick = { vm.documentsChoix(format = "pdf") }, leadingIcon = { Icon(Icons.Filled.PictureAsPdf, null, Modifier.size(16.dp)) }, label = { Text("PDF") })
                    }
                    Text("Méthode de lecture", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(selected = d.methode == "fin", onClick = { vm.documentsChoix(methode = "fin") }, leadingIcon = { Icon(Icons.Filled.CloudDone, null, Modifier.size(16.dp)) }, label = { Text("Quand terminé", fontSize = 12.sp) })
                        FilterChip(selected = d.methode == "page", onClick = { vm.documentsChoix(methode = "page") }, leadingIcon = { Icon(Icons.Filled.ViewAgenda, null, Modifier.size(16.dp)) }, label = { Text("Page par page", fontSize = 12.sp) })
                    }
                    Text(if (d.methode == "fin") "SAWALI lit toute la période (jours chargés coupés par heures, reprises automatiques) puis le téléphone récupère le résultat : recommandé pour les longues périodes."
                         else "Le téléphone lit la période par tranches de 7 jours, l'une après l'autre : l'écran doit rester ouvert ; un jour de plus de 200 pièces est coupé.", color = Couleurs.Gris, fontSize = 12.sp)
                    Text("Le fichier est enregistré tout seul dans Téléchargements / ${FichiersTelechargement.DOSSIER} de cet appareil.", color = Couleurs.Gris, fontSize = 12.sp)
                }
            }
            BoutonAction("Générer l'historique des pièces", Icons.Filled.Download, !e.enCours) { vm.genererDocument(false) }
            Text("Reçus de caisse et factures d'hospitalisation, ${d.maxHistorique} jours au plus (réglable dans Paramètres).", color = Couleurs.Gris, fontSize = 12.sp)
            if (admin) {
                BoutonAction("Générer les jours sans facture", Icons.Filled.EventBusy, !e.enCours, plein = false) { vm.genererDocument(true) }
                Text("Jours de la période sans aucun reçu ni facture, ${d.maxSansFacture} jours au plus (réservé à l'administrateur).", color = Couleurs.Gris, fontSize = 12.sp)
            }
            if (d.progression.isNotBlank()) Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Couleurs.Orange); Spacer(Modifier.width(8.dp)); Text(d.progression, fontSize = 13.sp, modifier = Modifier.weight(1f))
                IconButton(onClick = { vm.annulerDocument() }) { Icon(Icons.Filled.Cancel, "Annuler la génération", tint = Couleurs.Rouge) }
            }
            // Lot M22.5 : préparation lancée mais pas récupérée (application quittée, coupure) : on la reprend là où elle est
            val attente = if (e.enCours) null else vm.preparationEnAttente()
            if (attente != null) Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFFFF7ED)), border = BorderStroke(1.5.dp, Couleurs.Orange)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Préparation en attente : du ${jourFr(attente.optString("debut"))} au ${jourFr(attente.optString("fin"))}", fontWeight = FontWeight.Bold, color = Couleurs.Orange)
                    BoutonAction("Reprendre", Icons.Filled.Refresh, true) { vm.reprendreDocument() }
                    BoutonAction("Abandonner", Icons.Filled.Cancel, true, plein = false) { vm.abandonnerPreparation() }
                }
            }
            if (d.avertissement.isNotBlank()) Text("⚠ ${d.avertissement}", color = Couleurs.Rouge, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            // Lot M17.2 : motif de l'arrêt, gardé à l'écran jusqu'à la prochaine génération (plus de message qui disparaît)
            if (d.erreur.isNotBlank()) Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFFEF2F2)), border = BorderStroke(1.5.dp, Couleurs.Rouge)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Filled.ErrorOutline, null, tint = Couleurs.Rouge); Spacer(Modifier.width(6.dp)); Text("Génération interrompue", fontWeight = FontWeight.Bold, color = Couleurs.Rouge) }
                    Text(d.erreur, fontSize = 13.sp)
                }
            }
            // Écran gardé allumé pendant une génération : la mise en veille coupait la connexion (constaté sur les longues périodes)
            val vue = androidx.compose.ui.platform.LocalView.current
            androidx.compose.runtime.DisposableEffect(d.progression.isNotBlank()) {
                vue.keepScreenOn = d.progression.isNotBlank()
                onDispose { vue.keepScreenOn = false }
            }
            BlocReimpression(e, vm, avecPeriode = false)
            d.dernier?.let { f ->
                Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFECFDF5)), border = BorderStroke(1.5.dp, Couleurs.Vert)) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Filled.CheckCircle, null, tint = Couleurs.Vert); Spacer(Modifier.width(6.dp)); Text("Document téléchargé", fontWeight = FontWeight.Bold, color = Couleurs.Vert) }
                        Text(f.nom, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        Text("Dossier : ${f.endroit} · ${f.lignes} ligne(s)", color = Couleurs.Gris, fontSize = 12.sp)
                        if (f.uri != null) OutlinedButton(onClick = { if (!FichiersTelechargement.ouvrir(ctx, f)) vm.dire("Aucune application pour ouvrir ce fichier : ouvrez-le depuis Fichiers.") }) {
                            Icon(Icons.Filled.OpenInNew, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Ouvrir le document")
                        }
                    }
                }
            }
            // Procédure rappelée à la FIN de la génération (demande du propriétaire) : mise à jour des jours sans reçus
            if (d.procedureVue) Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFFFF7ED)), border = BorderStroke(1.5.dp, Couleurs.OrangeFonce)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Filled.Checklist, null, tint = Couleurs.OrangeFonce); Spacer(Modifier.width(6.dp)); Text("Mise à jour des jours sans reçus : la procédure", fontWeight = FontWeight.Bold, color = Couleurs.OrangeFonce) }
                    PROCEDURE_JOURS_SANS_RECUS.forEachIndexed { i, t -> Row { Text("${i + 1}.", fontWeight = FontWeight.Bold, modifier = Modifier.width(22.dp)); Text(t, fontSize = 13.sp) } }
                }
            }
        }
        PiedVersion()
    }
}

/** Lot M19.1 — recherche et réimpression d'un reçu / d'une facture d'hospitalisation : liste, clic, affichage (fenêtre), impression PDF partageable. Utilisé dans « Documents de caisse » et depuis le « Registre des prestations ». */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BlocReimpression(e: UiEtat, vm: AppViewModel, avecPeriode: Boolean) {
    val d = e.documents
    val ctx = LocalContext.current
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
    // Lot M19 : réimprimer le reçu d'un patient retrouvé selon des critères (période et nature choisies plus haut + texte)
        Card(colors = CardDefaults.cardColors(containerColor = Color.White), border = BorderStroke(1.dp, Color(0xFFCBD5E1))) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Filled.Print, null, tint = Couleurs.BleuCiel); Spacer(Modifier.width(6.dp)); Text("Réimprimer un reçu", fontWeight = FontWeight.Bold, color = Couleurs.BleuNuit) }
                Text("Cherche dans la période et la nature choisies ci-dessus (reçus ET factures d'hospitalisation). Tapez un n° de reçu, un nom de patient, un dossier (ou plusieurs mots), puis touchez le reçu voulu dans la liste : il s'affiche avant d'être imprimé.", color = Couleurs.Gris, fontSize = 12.sp)
                if (avecPeriode) {
            Row(verticalAlignment = Alignment.CenterVertically) { Text("Du", Modifier.width(30.dp)); SelecteurJour(d.debut) { vm.documentsChoix(debut = it) } }
            Row(verticalAlignment = Alignment.CenterVertically) { Text("Au", Modifier.width(30.dp)); SelecteurJour(d.fin) { vm.documentsChoix(fin = it) } }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("tous" to "Tous", "recus" to "Reçus de caisse", "factures" to "Factures d'hospitalisation").forEach { (cle, lib) ->
                    FilterChip(selected = d.nature == cle, onClick = { vm.documentsChoix(nature = cle) }, label = { Text(lib, fontSize = 12.sp) })
                }
            }
        }
        OutlinedTextField(value = d.critere, onValueChange = { vm.documentsChoix(critere = it) }, label = { Text("N° de reçu, patient ou dossier") }, singleLine = true,
                    leadingIcon = { Icon(Icons.Filled.Search, null) }, modifier = Modifier.fillMaxWidth())
                BoutonAction("Rechercher les reçus", Icons.Filled.Search, !e.enCours, plein = false) { vm.rechercherRecus() }
                if (d.trouvees.isNotEmpty()) TableauPiecesTrouvees(e, vm)
            }
        }
        FenetreApercuRecu(e, vm)
    }
}

/** Lot M19.1 — écran « Réimprimer un reçu » ouvert depuis le Registre des prestations (période et patient du registre repris) : recherche → liste → clic → affichage → impression. */
@Composable
fun EcranReimpression(e: UiEtat, vm: AppViewModel) {
    val d = e.documents
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Réimprimer Un Reçu", e.statut), { vm.retour() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Patients hospitalisés compris : la liste montre les reçus ET les factures d'hospitalisation ; touchez celui que vous voulez pour l'afficher, puis imprimez-le.", color = Couleurs.Gris, fontSize = 12.sp)
            BlocReimpression(e, vm, avecPeriode = true)
            if (d.progression.isNotBlank()) Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Couleurs.Orange); Spacer(Modifier.width(8.dp)); Text(d.progression, fontSize = 13.sp, modifier = Modifier.weight(1f))
                IconButton(onClick = { vm.annulerDocument() }) { Icon(Icons.Filled.Cancel, "Annuler la recherche", tint = Couleurs.Rouge) }
            }
            if (d.avertissement.isNotBlank()) Text("⚠ ${d.avertissement}", color = Couleurs.Rouge, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            if (d.erreur.isNotBlank()) Text("Recherche interrompue : ${d.erreur}", color = Couleurs.Rouge, fontSize = 13.sp)
        }
        PiedVersion()
    }
}

/**
 * Lot M19.2 — liste des reçus / factures trouvés, présentée en TABLEAU (règles du propriétaire) : colonnes N° de pièce, Date/heure, Patient, Montant (à droite), toutes triables d'un toucher
 * sur l'en-tête (▲ ▼) ; ligne sélectionnée = fond orange à police bleu nuit ; totaux collés sous le tableau. UN toucher sélectionne la ligne, le bouton « Imprimer la sélection » imprime
 * son détail ; DOUBLE toucher ou APPUI LONG ouvre le détail à l'écran.
 */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun TableauPiecesTrouvees(e: UiEtat, vm: AppViewModel) {
    val d = e.documents
    var colonne by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(1) }     // 0 n°, 1 date/heure, 2 patient, 3 montant
    var croissant by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    val tri = compareBy<PieceCaisse> { p -> when (colonne) { 0 -> sansAccents(p.reference); 2 -> sansAccents(p.dossier); 3 -> sansAccents(p.patient); 4 -> p.montant; else -> p.dateHeure } as Comparable<Any> }
    val lignes = d.trouvees.sortedWith(if (croissant) tri else tri.reversed()).take(200)
    val choisie = d.trouvees.firstOrNull { it.reference == d.selectionPiece }
    Text("${d.trouvees.size} pièce(s) trouvée(s)${if (d.trouvees.size > 200) " — les 200 premières sont affichées, précisez le critère" else ""}", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
    Text("Touchez une ligne pour la sélectionner ; double toucher ou appui long : ouvrir le détail.", color = Couleurs.Gris, fontSize = 12.sp)
    Column(Modifier.fillMaxWidth().border(1.dp, Color(0xFFCBD5E1))) {
        Row(Modifier.fillMaxWidth().background(Couleurs.BleuNuit).padding(horizontal = 6.dp, vertical = 8.dp)) {
            listOf("N° de pièce" to 1.2f, "Date/heure" to 1.0f, "Dossier" to 0.9f, "Patient" to 1.3f, "Montant" to 0.9f).forEachIndexed { i, (titre, poids) ->
                Row(Modifier.weight(poids).clickable { if (colonne == i) croissant = !croissant else { colonne = i; croissant = true } }, horizontalArrangement = if (i == 4) Arrangement.End else Arrangement.Start) {
                    Text(titre + if (colonne == i) (if (croissant) " ▲" else " ▼") else " ⇅", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 11.sp, maxLines = 1)
                }
            }
        }
        Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
            lignes.forEach { pc ->
                val sel = pc.reference == d.selectionPiece
                val encre = if (sel) Couleurs.BleuNuit else Color(0xFF1E293B)
                Row(Modifier.fillMaxWidth().background(if (sel) Couleurs.Orange else Color.Transparent)
                    .combinedClickable(enabled = !e.enCours, onClick = { vm.selectionnerPiece(pc.reference) }, onDoubleClick = { vm.afficherRecu(pc) }, onLongClick = { vm.afficherRecu(pc) })
                    .padding(horizontal = 6.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(pc.reference, Modifier.weight(1.2f), color = if (sel) encre else Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                    Text("${jourFr(pc.dateHeure.take(10)).take(5)} ${pc.dateHeure.drop(11).take(5)}", Modifier.weight(1.0f), color = encre, fontSize = 12.sp)
                    Text(pc.dossier.ifBlank { "—" }, Modifier.weight(0.9f), color = encre, fontSize = 12.sp, maxLines = 1)
                    Text(pc.patient.ifBlank { "—" }, Modifier.weight(1.3f), color = encre, fontSize = 12.sp, maxLines = 2)
                    Text(formaterMontantCourt(pc.montant), Modifier.weight(0.9f), color = if (sel) encre else Couleurs.Vert, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, textAlign = androidx.compose.ui.text.style.TextAlign.End)
                }
                HorizontalDivider(color = Color(0xFFE2E8F0))
            }
        }
        // totaux collés sous le tableau : nombre de lignes affichées et somme des montants
        Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 6.dp, vertical = 8.dp)) {
            Text("${lignes.size} ligne(s)", Modifier.weight(4.4f), fontWeight = FontWeight.Bold, fontSize = 12.sp)
            Text(formaterMontantCourt(lignes.sumOf { it.montant }), Modifier.weight(0.9f), fontWeight = FontWeight.Bold, fontSize = 12.sp, textAlign = androidx.compose.ui.text.style.TextAlign.End)
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        BoutonAction(if (choisie != null) "Imprimer ${choisie.reference}" else "Imprimer la sélection", Icons.Filled.Print, choisie != null && !e.enCours) { choisie?.let { vm.imprimerPiece(it) } }
        BoutonAction("Ouvrir", Icons.Filled.Visibility, choisie != null && !e.enCours, plein = false) { choisie?.let { vm.afficherRecu(it) } }
    }
    // Lot M21 : format Biolog, réservé à l'administrateur (reçus de caisse « R-… » payés)
    if (e.droits?.administrateur == true) BoutonAction(if (choisie != null) "Imprimer ${choisie.reference} au format Biolog" else "Imprimer au format Biolog", Icons.Filled.Print, choisie != null && !e.enCours, plein = false) { choisie?.let { vm.imprimerBiolog(it) } }
    d.recuImprime?.takeIf { d.apercu == null }?.let { f ->
        val ctx = LocalContext.current
        Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFECFDF5)), border = BorderStroke(1.5.dp, Couleurs.Vert)) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Filled.CheckCircle, null, tint = Couleurs.Vert); Spacer(Modifier.width(6.dp)); Text("Reçu imprimé (PDF)", fontWeight = FontWeight.Bold, color = Couleurs.Vert) }
                Text(f.nom, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { if (!PartageRecu.partager(ctx, d.recuCache, f.nom)) vm.dire("Partage impossible : ouvrez le fichier depuis ${f.endroit}.") }) { Icon(Icons.Filled.Share, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Partager") }
                    if (f.uri != null) OutlinedButton(onClick = { if (!FichiersTelechargement.ouvrir(ctx, f)) vm.dire("Aucune application pour ouvrir ce fichier : ouvrez-le depuis Fichiers.") }) { Icon(Icons.Filled.OpenInNew, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Ouvrir le PDF") }
                }
            }
        }
    }
}

/** Lot M19 — fenêtre d'affichage d'un reçu ou d'une facture (n° de pièce, date, dossier, patient, lignes, total) avec « Imprimer (PDF) », puis « Partager » / « Ouvrir ». */
@Composable
fun FenetreApercuRecu(e: UiEtat, vm: AppViewModel) {
    val d = e.documents
    val ctx = LocalContext.current
    d.apercu?.let { det ->
        val pc = d.apercuPiece
        AlertDialog(onDismissRequest = { vm.fermerApercuRecu() },
            icon = { Icon(Icons.Filled.Receipt, null, tint = Couleurs.BleuCiel) },
            title = { Text("N° ${det.recu.reference}", fontWeight = FontWeight.Bold, color = Couleurs.BleuCiel) },
            text = {
                Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("Date : ${jourFr(det.recu.dateVente)} ${det.recu.heure}".trim(), fontWeight = FontWeight.SemiBold)
                    Text("Dossier : ${pc?.dossier?.ifBlank { "—" } ?: "—"}", fontWeight = FontWeight.SemiBold)
                    // lot M22.4 : n° du patient (Matricule de VenteClinique), montré seulement quand il est connu
                    pc?.matricule?.takeIf { it.isNotBlank() }?.let { Text("ID patient : $it", fontWeight = FontWeight.SemiBold) }
                    Text("Patient : ${det.recu.patient.ifBlank { "—" }}", fontSize = 13.sp)
                    if (det.recu.caissier.isNotBlank()) Text("Caissier : ${det.recu.caissier}", fontSize = 13.sp, color = Couleurs.Gris)
                    HorizontalDivider(Modifier.padding(vertical = 4.dp))
                    det.lignes.forEach { l -> Row { Text("${formaterMontantCourt(l.quantite)} × ${l.designation}", Modifier.weight(1f), fontSize = 12.sp); Text(formaterMontantCourt(l.montant), fontSize = 12.sp, fontWeight = FontWeight.SemiBold) } }
                    HorizontalDivider(Modifier.padding(vertical = 4.dp))
                    Text("Total : ${formaterMontant(det.total.takeIf { it > 0 } ?: det.recu.montant)}", fontWeight = FontWeight.Bold, color = Couleurs.BleuNuit)
                    if (det.recu.partAssure > 0 || det.recu.partAssureur > 0) Text("Part assuré ${formaterMontant(det.recu.partAssure)} · part assureur ${formaterMontant(det.recu.partAssureur)}", fontSize = 12.sp, color = Couleurs.Gris)
                    d.recuImprime?.let { f -> Text("PDF prêt : ${f.nom}", color = Couleurs.Vert, fontWeight = FontWeight.SemiBold, fontSize = 12.sp) }
                    if (e.droits?.administrateur == true && d.recuImprime == null && pc != null) BoutonAction("Imprimer au format Biolog", Icons.Filled.Print, !e.enCours, plein = false) { vm.imprimerBiolog(pc) }
                }
            },
            confirmButton = {
                if (d.recuImprime == null) Button(onClick = { vm.imprimerApercu() }, enabled = !e.enCours) { Icon(Icons.Filled.Print, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Imprimer (PDF)") }
                else Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Button(onClick = { d.recuImprime?.let { f -> if (!PartageRecu.partager(ctx, d.recuCache, f.nom)) vm.dire("Partage impossible : ouvrez le fichier depuis ${f.endroit}.") } }) { Icon(Icons.Filled.Share, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Partager") }
                    d.recuImprime?.takeIf { it.uri != null }?.let { f -> OutlinedButton(onClick = { if (!FichiersTelechargement.ouvrir(ctx, f)) vm.dire("Aucune application pour ouvrir ce fichier : ouvrez-le depuis Fichiers.") }) { Icon(Icons.Filled.OpenInNew, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Ouvrir") } }
                }
            },
            dismissButton = { TextButton(onClick = { vm.fermerApercuRecu() }) { Icon(Icons.Filled.Close, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Fermer") } })
    }
}
