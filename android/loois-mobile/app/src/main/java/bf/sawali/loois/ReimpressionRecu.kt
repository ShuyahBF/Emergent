package bf.sawali.loois

import android.content.Context
import android.content.Intent
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import androidx.core.content.FileProvider
import java.io.ByteArrayOutputStream
import java.io.File
import java.text.Normalizer

// Lot M19 — réimpression d'un reçu (ou d'une facture d'hospitalisation) : recherche selon des critères, puis PDF SIMPLE (pas la mise en page de Biolog) partageable par Android.

/** Texte sans accents ni majuscules : « Awa BADINI » et « awa badiní » se retrouvent. */
fun sansAccents(t: String): String = Normalizer.normalize(t, Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "").lowercase()

/**
 * Pièces qui répondent au critère saisi : chaque mot doit se retrouver dans le numéro de reçu, le patient, le dossier ou le preneur en charge (sans accents ni majuscules).
 * Critère vide = toutes les pièces (le tableau montre alors les premières). Ordre conservé : la plus récente d'abord.
 */
fun filtrerPieces(pieces: List<PieceCaisse>, critere: String): List<PieceCaisse> {
    val mots = sansAccents(critere).split(Regex("\\s+")).filter { it.isNotBlank() }
    val retenues = if (mots.isEmpty()) pieces else pieces.filter { p ->
        val cible = sansAccents("${p.reference} ${p.patient} ${p.dossier} ${p.matricule} ${p.preneur}")   // lot M22.4 : on peut chercher par ID patient
        mots.all { cible.contains(it) }
    }
    return retenues.sortedWith(compareByDescending<PieceCaisse> { it.dateHeure }.thenBy { it.reference })
}

/** Nom du fichier PDF d'un reçu : « Recu_R-0003_2026-11-26.pdf » (le « / » d'une facture devient « - »). */
fun nomFichierRecu(reference: String, dateIso: String): String = "Recu_${reference.replace(Regex("[^A-Za-z0-9._-]"), "-")}_${dateIso.take(10)}.pdf"

/** Reçu simple en PDF (A5 portrait, PdfDocument d'Android) : numéro de reçu, date et dossier bien visibles, lignes, total et parts. Pagination si le reçu est long. */
object RecuPdf {
    private const val L = 420; private const val H = 595; private const val M = 28f

    private fun peinture(taille: Float, gras: Boolean = false, couleur: Int = 0xFF0A1E3D.toInt()) =
        Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = taille; color = couleur; typeface = Typeface.create(Typeface.DEFAULT, if (gras) Typeface.BOLD else Typeface.NORMAL) }

    private fun couper(p: Paint, texte: String, largeur: Float): String {
        if (p.measureText(texte) <= largeur) return texte
        var t = texte
        while (t.length > 1 && p.measureText("$t…") > largeur) t = t.dropLast(1)
        return "$t…"
    }

    fun construire(d: DetailRecu, dossier: String, zone: String, imprimeLe: String): ByteArray {
        val r = d.recu
        val facture = r.reference.contains("/")
        val doc = PdfDocument()
        val titre = peinture(15f, true); val grand = peinture(17f, true); val normal = peinture(10f); val gras = peinture(10f, true); val gris = peinture(8.5f, false, 0xFF64748B.toInt())
        val droite = peinture(10f).apply { textAlign = Paint.Align.RIGHT }; val droiteGras = peinture(10f, true).apply { textAlign = Paint.Align.RIGHT }
        val trait = Paint().apply { color = 0xFFCBD5E1.toInt(); strokeWidth = 0.8f }
        val xQte = L - M - 150f; val xPu = L - M - 75f; val xMt = L - M
        var page = 0
        lateinit var p: PdfDocument.Page
        var y = 0f
        fun nouvellePage() {
            if (page > 0) doc.finishPage(p)
            page++; p = doc.startPage(PdfDocument.PageInfo.Builder(L, H, page).create()); y = M + 8f
            if (page == 1) {
                p.canvas.drawText(if (facture) "FACTURE D'HOSPITALISATION" else "REÇU DE CAISSE", M, y, titre); y += 8f
                p.canvas.drawText("Réimpression${if (zone.isNotBlank()) " · $zone" else ""}", M, y + 8f, gris); y += 26f
                // Les trois repères que l'on cherche d'abord : numéro, date, dossier
                p.canvas.drawText("N° ${r.reference}", M, y, grand); y += 20f
                p.canvas.drawText("Date : ${jourFr(r.dateVente)} ${r.heure}".trim(), M, y, gras); y += 15f
                p.canvas.drawText("Dossier : ${dossier.ifBlank { "—" }}", M, y, gras); y += 18f
                p.canvas.drawLine(M, y, L - M, y, trait); y += 14f
                p.canvas.drawText(couper(normal, "Patient : ${r.patient.ifBlank { "—" }}", L - 2 * M), M, y, normal); y += 14f
                if (r.caissier.isNotBlank()) { p.canvas.drawText("Caissier : ${r.caissier}", M, y, normal); y += 14f }
                y += 4f
            } else { p.canvas.drawText("N° ${r.reference} (suite)", M, y, gras); y += 18f }
            p.canvas.drawText("Désignation", M, y, gras); p.canvas.drawText("Qté", xQte, y, droiteGras); p.canvas.drawText("P.U.", xPu, y, droiteGras); p.canvas.drawText("Montant", xMt, y, droiteGras)
            y += 5f; p.canvas.drawLine(M, y, L - M, y, trait); y += 13f
        }
        nouvellePage()
        for (l in d.lignes) {
            if (y > H - 130f) nouvellePage()
            p.canvas.drawText(couper(normal, l.designation, xQte - 40f - M), M, y, normal)
            p.canvas.drawText(formaterMontantCourt(l.quantite), xQte, y, droite); p.canvas.drawText(formaterMontantCourt(l.prixUnitaire), xPu, y, droite); p.canvas.drawText(formaterMontantCourt(l.montant), xMt, y, droite)
            y += 14f
        }
        if (y > H - 110f) nouvellePage()
        y += 2f; p.canvas.drawLine(M, y, L - M, y, trait); y += 16f
        p.canvas.drawText("TOTAL", M, y, grand); p.canvas.drawText(formaterMontant(d.total.takeIf { it > 0 } ?: r.montant), xMt, y, peinture(17f, true).apply { textAlign = Paint.Align.RIGHT }); y += 18f
        if (r.partAssure > 0 || r.partAssureur > 0) {
            p.canvas.drawText("Part assuré", M, y, normal); p.canvas.drawText(formaterMontant(r.partAssure), xMt, y, droite); y += 13f
            p.canvas.drawText("Part assureur${if (r.ppc > 0) " (${formaterMontantCourt(r.ppc)} %)" else ""}", M, y, normal); p.canvas.drawText(formaterMontant(r.partAssureur), xMt, y, droite); y += 13f
        }
        d.infos.regle?.let { p.canvas.drawText(if (it) "Réglé" else "Non réglé", M, y + 4f, gras); y += 14f }
        p.canvas.drawText("Imprimé le $imprimeLe · Loois mobile", M, H - M + 4f, gris)
        doc.finishPage(p)
        val sortie = ByteArrayOutputStream()
        doc.writeTo(sortie)                      // writeTo ferme déjà le document : pas de close() ensuite
        return sortie.toByteArray()
    }
}

/** Partage du PDF par Android (WhatsApp, e-mail, Drive…) : copie dans le cache partageable (FileProvider « fichiers »), puis feuille de partage. */
object PartageRecu {
    fun copierDansCache(ctx: Context, nom: String, octets: ByteArray): String {
        val dossier = File(ctx.cacheDir, "partage").apply { mkdirs() }
        return File(dossier, nom).also { it.writeBytes(octets) }.absolutePath
    }

    fun partager(ctx: Context, cheminCache: String, nom: String): Boolean {
        val f = File(cheminCache)
        if (!f.exists()) return false
        return try {
            val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fichiers", f)
            val envoi = Intent(Intent.ACTION_SEND).setType(MIME_PDF).putExtra(Intent.EXTRA_STREAM, uri).putExtra(Intent.EXTRA_SUBJECT, nom).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            // CORRECTIF M22.2 : la feuille de partage reste dans la pile de Loois mobile (retour = Loois mobile, pas l'application récente précédente)
            val feuille = Intent.createChooser(envoi, "Partager le reçu")
            if (ctx !is android.app.Activity) feuille.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ctx.startActivity(feuille); true
        } catch (e: Exception) { false }
    }
}
