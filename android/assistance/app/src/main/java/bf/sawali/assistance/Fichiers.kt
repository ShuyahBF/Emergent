package bf.sawali.assistance

import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.InputStream
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

/**
 * Fichiers d'une séance « Contrôler ». Le technicien ne voit que deux dossiers : « Fichiers reçus » (ce qu'il a lui-même envoyé)
 * et « Dossier partagé » (choisi par la personne). Rien d'autre de l'appareil n'est accessible.
 */
class Fichiers(private val c: Context, private val voie: () -> Voie) {
    /** Par où repartent les réponses : le relais SAWALI, ou la liaison directe (`directe`). */
    class Voie(val directe: Boolean, val texte: (JSONObject) -> Unit, val binaire: (ByteArray) -> Unit, val file: () -> Long,
               val ouverte: () -> Boolean, val declarer: (String, String, Long) -> Unit)

    private fun texte(m: JSONObject) = voie().texte(m)

    private class Reception(val flux: RandomAccessFile, val partiel: File, val nom: String, val attendu: Long, val dossier: String, var recu: Long)
    private class Source(val nom: String, val taille: Long, val modifie: Long, val ouvrir: () -> InputStream?)

    private val receptions = ConcurrentHashMap<Long, Reception>()
    private val arretes = ConcurrentHashMap.newKeySet<Long>()
    private var prochain = 1L
    @Volatile private var ferme = false

    private val dossierPartiels = File(c.filesDir, "partiels").apply {
        mkdirs()
        listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 7L * 86_400_000 }?.forEach { it.delete() }
    }
    private fun partage(): Uri? = Stockage(c).dossierPartage?.let { Uri.parse(it) }

    // ---- Réception (technicien → appareil) ------------------------------------------------------------------
    private fun recu(id: Long, ok: Boolean, chemin: String, detail: String) =
        texte(JSONObject().put("type", "fichier_recu").put("id", id).put("ok", ok).put("chemin", chemin).put("detail", detail))

    fun debut(m: JSONObject) {
        val id = m.optLong("id")
        val taille = m.optLong("taille", -1)
        if (taille < 0 || taille > Logique.TAILLE_MAX_FICHIER) { recu(id, false, "", "Fichier trop volumineux (2 Go au plus)."); return }
        try {
            if (taille > dossierPartiels.usableSpace - 50_000_000) { recu(id, false, "", "Espace insuffisant sur l'appareil."); return }
            val nom = Logique.nomSur(m.optString("nom"))
            val cle = MessageDigest.getInstance("SHA-256").digest("$nom|$taille|${m.optLong("modifie")}".toByteArray()).joinToString("") { "%02x".format(it) }.take(32)
            val partiel = File(dossierPartiels, "$cle.part")
            val reprise = m.optBoolean("reprise")
            val deja = if (reprise && partiel.exists() && partiel.length() <= taille) partiel.length() else 0L
            val flux = RandomAccessFile(partiel, "rw")
            flux.setLength(deja); flux.seek(deja)
            receptions.put(id, Reception(flux, partiel, nom, taille, m.optString("chemin"), deja))?.flux?.close()
            voie().let { if (it.directe) it.declarer("recu", nom, taille) }   // SAWALI ne voit pas passer ce fichier : on le lui dit
            if (reprise) texte(JSONObject().put("type", "fichier_pret").put("id", id).put("octets", deja))
        } catch (e: Exception) { recu(id, false, "", "Écriture impossible.") }
    }

    fun morceau(trame: ByteArray) {
        if (trame.size < 5) return
        val id = Logique.identifiantTrame(trame)
        val r = receptions[id] ?: return
        val n = trame.size - 5
        if (r.recu + n > r.attendu) { annuler(id); return }
        r.flux.write(trame, 5, n)
        r.recu += n
    }

    fun annuler(id: Long) {
        receptions.remove(id)?.let { try { it.flux.close() } catch (e: Exception) { }; it.partiel.delete() }
    }

    fun fin(id: Long) {
        val r = receptions.remove(id) ?: return
        r.flux.close()
        if (r.recu != r.attendu) { recu(id, false, "", "Fichier incomplet : envoi interrompu (reprise possible)."); return }
        try {
            val chemin = ranger(r)
            r.partiel.delete()
            recu(id, true, chemin, "")
        } catch (e: Exception) { recu(id, false, "", "Enregistrement impossible sur l'appareil.") }
    }

    /** Range le fichier dans le dossier choisi par la personne, sinon dans Téléchargements. Jamais d'écrasement. */
    private fun ranger(r: Reception): String {
        val morceaux = Logique.morceaux(r.dossier)
        val racine = partage()
        if (racine != null && Logique.versDossierChoisi(r.dossier, true, RECUS)) {
            // Sous-dossier visé par le technicien (« Dossier partagé/… »), sinon la racine du dossier choisi
            val sous = if (morceaux.firstOrNull() == PARTAGE) morceaux.drop(1) else emptyList()
            try {
                val dossier = documentDe(racine, sous)
                if (dossier != null) {
                    val cree = DocumentsContract.createDocument(c.contentResolver, DocumentsContract.buildDocumentUriUsingTree(racine, dossier),
                        "application/octet-stream", r.nom) ?: throw IllegalStateException()
                    c.contentResolver.openOutputStream(cree)!!.use { sortie -> r.partiel.inputStream().use { it.copyTo(sortie) } }
                    return (listOf(PARTAGE) + sous + r.nom).joinToString("/")
                }
            } catch (e: Exception) { }      // dossier supprimé ou refusé par Android : le fichier va dans Téléchargements
        }
        if (Build.VERSION.SDK_INT >= 29) {
            val v = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, r.nom)
                put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/$SOUS_DOSSIER")
            }
            val uri = c.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v) ?: throw IllegalStateException()
            c.contentResolver.openOutputStream(uri)!!.use { sortie -> r.partiel.inputStream().use { it.copyTo(sortie) } }
        } else {
            val dossier = ancienDossier()
            var cible = File(dossier, r.nom)
            var i = 2
            while (cible.exists()) cible = File(dossier, "${i++} - ${r.nom}")
            r.partiel.copyTo(cible)
        }
        return "$RECUS/${r.nom}"
    }

    private fun ancienDossier() = File(c.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: c.filesDir, SOUS_DOSSIER).apply { mkdirs() }

    // ---- Parcours et envoi (appareil → technicien) ---------------------------------------------------------
    private fun documentDe(racine: Uri, chemin: List<String>): String? {
        var id = DocumentsContract.getTreeDocumentId(racine)
        for (nom in chemin) id = enfants(racine, id).firstOrNull { it.nom == nom && it.dossier }?.id ?: return null
        return id
    }

    private class Doc(val id: String, val nom: String, val dossier: Boolean, val taille: Long, val modifie: Long)

    private fun enfants(racine: Uri, parent: String): List<Doc> {
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(racine, parent)
        val colonnes = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE, DocumentsContract.Document.COLUMN_SIZE, DocumentsContract.Document.COLUMN_LAST_MODIFIED)
        val liste = ArrayList<Doc>()
        c.contentResolver.query(uri, colonnes, null, null, null)?.use {
            while (it.moveToNext() && liste.size < 500) {
                val nom = it.getString(1) ?: continue
                if (!nom.startsWith(".")) liste.add(Doc(it.getString(0), nom, it.getString(2) == DocumentsContract.Document.MIME_TYPE_DIR, it.getLong(3), it.getLong(4)))
            }
        }
        return liste
    }

    private fun recus(): List<Source> {
        if (Build.VERSION.SDK_INT < 29) return ancienDossier().listFiles()?.filter { it.isFile }?.map { f -> Source(f.name, f.length(), f.lastModified()) { f.inputStream() } } ?: emptyList()
        val liste = ArrayList<Source>()
        val colonnes = arrayOf(MediaStore.Downloads._ID, MediaStore.Downloads.DISPLAY_NAME, MediaStore.Downloads.SIZE, MediaStore.Downloads.DATE_MODIFIED)
        c.contentResolver.query(MediaStore.Downloads.EXTERNAL_CONTENT_URI, colonnes, "${MediaStore.Downloads.RELATIVE_PATH} = ?",
            arrayOf("${Environment.DIRECTORY_DOWNLOADS}/$SOUS_DOSSIER/"), null)?.use {
            while (it.moveToNext() && liste.size < 500) {
                val uri = ContentUris.withAppendedId(MediaStore.Downloads.EXTERNAL_CONTENT_URI, it.getLong(0))
                liste.add(Source(it.getString(1) ?: continue, it.getLong(2), it.getLong(3) * 1000) { c.contentResolver.openInputStream(uri) })
            }
        }
        return liste
    }

    private fun entree(nom: String, dossier: Boolean, taille: Long, modifie: Long) = JSONObject().put("nom", nom).put("dossier", dossier)
        .put("taille", taille).put("modifie", if (modifie > 0) SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT).format(Date(modifie)) else JSONObject.NULL)

    fun lister(chemin: String) {
        val m = Logique.morceaux(chemin)
        val entrees = JSONArray()
        var erreur: String? = null
        var affiche = m.joinToString("/")
        try {
            val racine = partage()
            when {
                m.isEmpty() -> {
                    entrees.put(entree(RECUS, true, 0, 0))
                    if (racine != null) entrees.put(entree(PARTAGE, true, 0, 0))
                }
                m[0] == RECUS -> { affiche = RECUS; recus().forEach { entrees.put(entree(it.nom, false, it.taille, it.modifie)) } }
                m[0] == PARTAGE && racine != null -> {
                    val id = documentDe(racine, m.drop(1))
                    if (id == null) erreur = "Dossier introuvable."
                    else enfants(racine, id).sortedWith(compareBy({ !it.dossier }, { it.nom.lowercase() }))
                        .forEach { entrees.put(entree(it.nom, it.dossier, if (it.dossier) 0 else it.taille, it.modifie)) }
                }
                else -> erreur = "Dossier non partagé par la personne."
            }
        } catch (e: Exception) { erreur = "Lecture impossible." }
        val r = JSONObject().put("type", "fichiers_liste").put("chemin", affiche).put("entrees", entrees)
        if (erreur != null) r.put("erreur", erreur)
        texte(r)
    }

    private fun source(chemin: String): Source? {
        val m = Logique.morceaux(chemin)
        if (m.size < 2) return null
        if (m[0] == RECUS) return recus().firstOrNull { it.nom == m[1] }
        val racine = partage() ?: return null
        if (m[0] != PARTAGE) return null
        val dossier = documentDe(racine, m.subList(1, m.size - 1)) ?: return null
        val d = enfants(racine, dossier).firstOrNull { it.nom == m.last() && !it.dossier } ?: return null
        return Source(d.nom, d.taille, d.modifie) { c.contentResolver.openInputStream(DocumentsContract.buildDocumentUriUsingTree(racine, d.id)) }
    }

    fun envoyer(chemin: String, depuis: Long, modifie: Long) {
        val id = prochain++
        val v = voie()   // la même voie du début à la fin de ce fichier
        fun texte(m: JSONObject) = v.texte(m)
        fun fin(ok: Boolean, detail: String) = texte(JSONObject().put("type", "fichier_fin").put("id", id).put("ok", ok).put("detail", detail))
        Thread {
            try {
                val s = source(chemin) ?: return@Thread fin(false, "Fichier introuvable sur l'appareil.")
                if (s.taille > Logique.TAILLE_MAX_FICHIER) return@Thread fin(false, "Fichier trop volumineux (2 Go au plus).")
                val depart = if (depuis > 0 && modifie == s.modifie && depuis <= s.taille) depuis else 0L
                texte(JSONObject().put("type", "fichier_debut").put("id", id).put("nom", s.nom).put("taille", s.taille).put("depuis", depart).put("modifie", s.modifie))
                if (v.directe) v.declarer("envoye", s.nom, s.taille)
                s.ouvrir()!!.use { flux ->
                    var reste = depart
                    while (reste > 0) { val n = flux.skip(reste); if (n <= 0) break; reste -= n }
                    val bloc = ByteArray(Logique.MORCEAU)
                    while (!ferme) {
                        if (arretes.remove(id)) return@Thread fin(false, "annulé par le technicien")
                        val n = flux.read(bloc)
                        if (n < 0) break
                        while (!ferme && v.ouverte() && v.file() > 1_000_000) Thread.sleep(50)
                        if (!v.ouverte()) return@Thread   // liaison directe perdue : la console propose « Reprendre »
                        v.binaire(Logique.trameFichier(id, bloc, n))
                    }
                }
                if (!ferme) fin(true, "")
            } catch (e: Exception) { fin(false, "Lecture impossible.") }
        }.start()
    }

    fun arreterEnvoi(id: Long) { arretes.add(id) }

    /** Fin de séance : les réceptions inachevées gardent leur partiel (reprise possible pendant 7 jours). */
    fun fermer() {
        ferme = true
        receptions.values.forEach { try { it.flux.close() } catch (e: Exception) { } }
        receptions.clear()
    }

    companion object {
        const val RECUS = "Fichiers reçus"
        const val PARTAGE = "Dossier partagé"
        const val SOUS_DOSSIER = "Reçu du support SAWALI"
    }
}
