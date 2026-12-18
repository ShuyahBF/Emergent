package bf.sawali.loois

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

// ============================================================================ modèles (réponses de SAWALI)

data class StatutAppareil(val etat: String, val autorise: Boolean, val nomUtilisateur: String, val zone: String, val base: String, val client: String, val message: String,
                          val serveursLocaux: List<String> = emptyList(), val ticketLocal: String = "",
                          val zones: List<ZoneChoix> = emptyList(), val zoneRefusee: Boolean = false,   // lot M10 : zones au choix (vide = zone unique)
                          val reglages: Reglages? = null, val profilAppareil: String = "agent")                  // lot M11 : réglages décidés dans SAWALI

/** Lot M11 : réglages réseau décidés par le super-administrateur dans SAWALI (le téléphone ne les modifie plus). */
data class Reglages(val mode: String, val urlsLocales: List<String>) {
    /** Lot M12 : adresse principale (la première de la liste). */
    val urlLocale: String get() = urlsLocales.firstOrNull() ?: ""
}

/** Lot M10 : une zone que l'appareil peut choisir au lancement (liste établie par l'administrateur SAWALI dans la fiche du téléphone). */
data class ZoneChoix(val zone: String, val libelle: String, val base: String)

data class Droits(val administrateur: Boolean, val laboratoire: Boolean, val voirTousLesRecus: Boolean, val caisse: Boolean, val corrections: Boolean, val consultationSeule: Boolean,
                  val tableauDeBord: Boolean = false, val medecins: Boolean = false, val tiers: Boolean = false, val registre: Boolean = false, val journalSql: Boolean = false)     // medecins : lot M14 (comptes des médecins) ; tiers : lot M15 (Assurance et PreneurC) ; superviseur de Biolog

data class Utilisateur(val login: String, val groupe: String, val espace: String)

data class Recu(val reference: String, val dateVente: String, val heure: String, val dateHeureIso: String, val codeClient: String, val patient: String, val montant: Double,
                val caissier: String, val ppc: Double, val partAssure: Double, val partAssureur: Double, val lignesACorriger: Int = 0, val aCorriger: Boolean = false)

data class LigneRecu(val codeProduit: String, val designation: String, val domaine: String, val medecin: String, val quantite: Double, val prixUnitaire: Double, val montant: Double,
                     val joursValiditePropre: Int?, val joursValiditeEffective: Int, val necessiteCorrection: Boolean, val dateExpiration: String)

/** Informations de caisse d'un reçu (lot M5) : VID = code du vendeur ; réglé / visé : `null` = inconnu (jamais affiché « non » à tort). */
data class InfosRecu(val vid: String = "", val regle: Boolean? = null, val vise: Boolean? = null, val montantRegle: Double? = null, val montantTotal: Double? = null)

data class DetailRecu(val recu: Recu, val lignes: List<LigneRecu>, val total: Double, val validiteClinique: Int?, val aCorriger: Boolean, val infos: InfosRecu = InfosRecu())

/** Résultat de la recherche d'un reçu par son numéro : un seul reçu = on l'ouvre tout de suite ; plusieurs (fin de numéro) = on les propose. */
data class ResultatRecherche(val numero: String, val recus: List<Recu>)

// ============================================================================ connexion rapide et mémorisation par zone (lot M4)
/** Ce que le téléphone mémorise pour UNE zone (jamais de mot de passe) : dernier identifiant, méthodes de connexion rapide activées, méthode préférée, réglages réseau. */
data class ProfilZone(val login: String = "", val methodes: Set<String> = emptySet(), val preferee: String = "", val mode: String = "", val urlLocale: String = "")

val METHODES_RAPIDES = listOf("biometrie", "google", "cle")
fun libelleMethode(m: String) = when (m) { "biometrie" -> "Empreinte / visage"; "google" -> "Compte Google"; "cle" -> "Clé d'accès"; else -> m }

/** Clé stable d'une zone dans les préférences (« docx=CMC » → « docx_cmc »). */
fun cleZone(zone: String): String = zone.trim().lowercase().replace(Regex("[^a-z0-9]+"), "_").trim('_')

/** Lot M13 : sur un téléphone de SUPER-ADMINISTRATEUR, l'identifiant, les méthodes de connexion rapide et le secret biométrique sont communs à TOUTES les zones
 *  (clé « super_admin » au lieu de la zone) : changer de zone de lancement ne fait plus redemander d'activer ce qui l'est déjà. Les autres profils gardent une clé par zone.
 *  Côté SAWALI, les liaisons rapides se retrouvent par (appareil, méthode, identifiant), sans la zone : rien à changer là-bas ; l'identifiant doit exister dans la zone choisie. */
const val CLE_PROFIL_SUPER_ADMIN = "super_admin"

/** Lot M13.2 : code de la zone sur laquelle on est connecté (« CMC »), affiché dans le titre des écrans ; le code client, sinon la fin de la zone (« docx=CMC » → « CMC »). */
fun codeZone(s: StatutAppareil?): String = (s?.client?.trim().orEmpty()).ifBlank { s?.zone?.substringAfter('=', "")?.trim()?.uppercase().orEmpty() }
fun titreAvecZone(titre: String, s: StatutAppareil?): String = codeZone(s).let { if (it.isBlank()) titre else "$titre | $it" }
fun cleProfil(s: StatutAppareil?, zone: String): String = if (s?.profilAppareil == "super_admin") CLE_PROFIL_SUPER_ADMIN else zone

fun profilVersJson(p: ProfilZone): String = JSONObject().put("login", p.login).put("methodes", org.json.JSONArray(p.methodes.sorted())).put("preferee", p.preferee).put("mode", p.mode).put("url_locale", p.urlLocale).toString()

fun profilDepuisJson(texte: String?): ProfilZone {
    if (texte.isNullOrBlank()) return ProfilZone()
    return try {
        val j = JSONObject(texte)
        ProfilZone(j.optString("login"), (j.optJSONArray("methodes")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()).filter { it in METHODES_RAPIDES }.toSet(), j.optString("preferee"), j.optString("mode"), j.optString("url_locale"))
    } catch (e: Exception) { ProfilZone() }
}

/** Une connexion rapide activée, telle que SAWALI la liste. */
data class LiaisonRapide(val id: String, val methode: String, val detail: String, val creeLe: String, val dernierUsage: String)
data class ConfigRapide(val google: Boolean, val googleClientId: String, val rpId: String)

fun lireConfigRapide(j: JSONObject) = ConfigRapide(j.optBoolean("google"), j.optString("google_client_id"), j.optString("rp_id"))
fun lireLiaisons(j: JSONObject): List<LiaisonRapide> = j.optJSONArray("liaisons").liste { LiaisonRapide(it.texte("id"), it.texte("methode"), it.texte("detail"), it.texte("cree_le"), it.texte("dernier_usage")) }

data class LigneCaissier(val caissier: String, val nombre: Int, val montant: Double)
data class TableauJour(val date: String, val nombre: Int, val total: Double, val panierMoyen: Double, val parCaissier: List<LigneCaissier>)
data class JourSemaine(val date: String, val nombre: Int, val montant: Double)
data class Semaine(val fin: String, val jours: List<JourSemaine>, val total: Double, val nombre: Int)

data class ListeRecus(val date: String, val recus: List<Recu>, val total: Double, val tronque: Boolean, val portee: String, val nombreACorriger: Int = 0, val consultationSeule: Boolean = false)

// ============================================================================ médecins (lot M14 : table MédecinT, SAWALI lot 510)
/** Un compte de médecin. `id` = « Appelation / Code / Matricule » (00009) : vide pour un NOUVEAU médecin (le code est attribué par le serveur), jamais modifiable ensuite. */
data class Medecin(val id: String = "", val titre: String = "", val nom: String = "", val prenoms: String = "", val adresse: String = "", val telephone: String = "", val cellulaire: String = "",
                   val email: String = "", val domaine: String = "", val enActivite: Boolean = true, val commission: Double = 0.0, val retenue: Double = 0.0,
                   val domaineLibelle: String = "")      // `domaine` = CODE de la prestation (ce qui s'enregistre dans MédecinT.Domaine) ; `domaineLibelle` = son INTITULÉ (ce qui s'affiche partout)

/** Une spécialité : code enregistré (champ « Prestation ») et intitulé affiché. */
data class Specialite(val code: String, val libelle: String)

data class ListeMedecins(val medecins: List<Medecin>, val total: Int, val tronque: Boolean, val domaines: List<Specialite>)

/** Titres proposés (liste finie, règle 10) ; un titre déjà enregistré mais absent de la liste reste sélectionnable. */
val TITRES_MEDECIN = listOf("Dr", "Pr", "Mr", "Mme", "Mlle")

fun lireMedecin(j: JSONObject) = Medecin(j.optString("id"), j.optString("titre"), j.optString("nom"), j.optString("prenoms"), j.optString("adresse"), j.optString("telephone"), j.optString("cellulaire"),
    j.optString("email"), j.optString("domaine"), j.optBoolean("en_activite"), j.optDouble("commission", 0.0), j.optDouble("retenue", 0.0),
    j.optString("domaine_libelle").ifBlank { j.optString("domaine") })

fun lireListeMedecins(j: JSONObject): ListeMedecins {
    val a = j.optJSONArray("medecins"); val d = j.optJSONArray("domaines")
    return ListeMedecins(if (a == null) emptyList() else (0 until a.length()).map { lireMedecin(a.getJSONObject(it)) }, j.optInt("total"), j.optBoolean("tronque"),
        if (d == null) emptyList() else (0 until d.length()).map { d.getJSONObject(it) }.map { Specialite(it.optString("code"), it.optString("libelle").ifBlank { it.optString("code") }) })
}

/** Corps envoyé à SAWALI pour ajouter (id vide) ou modifier un médecin. */
fun medecinVersJson(m: Medecin): JSONObject = JSONObject().put("id", m.id).put("titre", m.titre).put("nom", m.nom).put("prenoms", m.prenoms).put("adresse", m.adresse).put("telephone", m.telephone)
    .put("cellulaire", m.cellulaire).put("email", m.email).put("domaine", m.domaine).put("en_activite", m.enActivite).put("commission", m.commission).put("retenue", m.retenue)

/** Contrôle fait sur le téléphone AVANT l'envoi (SAWALI refait les mêmes contrôles) : texte d'erreur, ou null si la fiche est enregistrable. */
fun erreurMedecin(m: Medecin): String? = when {
    m.nom.isBlank() -> "Le nom du médecin est obligatoire."
    m.nom.trim().length > 30 -> "Le nom est trop long (30 caractères au plus)."
    m.prenoms.trim().length > 50 -> "Les prénoms sont trop longs (50 caractères au plus)."
    m.cellulaire.trim().length > 10 -> "Le cellulaire est trop long (10 caractères au plus)."
    m.email.isNotBlank() && !Regex("^[^@\\s']+@[^@\\s']+\\.[^@\\s']+$").matches(m.email.trim()) -> "Adresse e-mail invalide."
    m.commission !in 0.0..100.0 || m.retenue !in 0.0..100.0 -> "Commission et retenue sont des pourcentages entre 0 et 100."
    else -> null
}

/** Recherche sur le téléphone (sans accents ni majuscules) dans le code, le titre, le nom, les prénoms et la spécialité. */
fun medecinCorrespond(m: Medecin, recherche: String): Boolean {
    fun norm(t: String) = java.text.Normalizer.normalize(t, java.text.Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "").uppercase().replace(Regex("[^A-Z0-9]+"), " ").trim()
    val cible = norm(recherche)
    return cible.isEmpty() || norm("${m.id} ${m.titre} ${m.nom} ${m.prenoms} ${m.domaineLibelle}").contains(cible)
}

// ============================================================================ tiers (lot M15 : tables Assurance et PreneurC, SAWALI lot 513 ; écrans calqués sur Biolog)
const val TYPE_ASSURANCE = "assurance"
const val TYPE_PRENEUR = "preneur"

/**
 * Une assurance ou un preneur en charge. `id` = le CODE (Assurance.Assurance / PreneurC.Code_PreneurC) : vide pour une NOUVELLE fiche (attribué par SAWALI à l'enregistrement, grisé comme dans Biolog), jamais modifiable ensuite.
 * Assurance : adresse, pénalités (penalites, dateEffet, pctPenalite), rccm, ifu. Preneur : bloc fiscal (raisonSociale … division), codeAssurance ; fraisBon, partFixe, plafond, limiteBons et typePpc sont LUS (colonnes de la liste de Biolog), jamais écrits.
 */
data class Tiers(val id: String = "", val nom: String = "", val telephone: String = "", val fax: String = "", val email: String = "", val ppc: Int = 0,
                 val adresse: String = "", val rccm: String = "", val ifu: String = "", val penalites: Boolean = false, val dateEffet: String = "", val pctPenalite: Double = 15.0,
                 val codeAssurance: String = "", val raisonSociale: String = "", val formeJuridique: String = "", val adresseGeo: String = "", val regime: String = "", val division: String = "",
                 val fraisBon: Double = 0.0, val partFixe: Double = 0.0, val plafond: Double = 0.0, val limiteBons: Int = 0, val typePpc: String = "")

/** Type Prise en Charge (liste de la fiche d'un preneur dans Biolog) : code enregistré dans TypePPC → libellé affiché. Un nouveau preneur est « BON NORMAL » par défaut. */
val TYPES_PPC = listOf(Specialite("INT", "INTERNE"), Specialite("BON", "BON NORMAL"), Specialite("EXT", "EXTERNE"))

/** Un souscripteur affilié à une assurance (preneur dont Code_Assurance est cette assurance) : « Liste des Souscripteurs Affiliés » de Biolog. */
data class Souscripteur(val id: String, val nom: String, val telephone: String, val plafond: Double, val ppc: Int, val codeAssurance: String)

/**
 * Fiches LUES jusqu'ici (la liste se lit par pages de 200) : `aSuite` = d'autres fiches suivent (« Charger la suite »), `suivant` = nombre de fiches déjà reçues (décalage de la page suivante), `recherche` = texte cherché
 * par SAWALI dans TOUTE la table (vide = liste complète). `assurances` = assurances proposées dans la fiche d'un preneur (code + nom) ; `formes` = formes juridiques déjà utilisées (suggestions) ; `souscripteurs` = preneurs rattachés.
 */
data class ListeTiers(val type: String, val fiches: List<Tiers>, val aSuite: Boolean, val suivant: Int, val recherche: String, val assurances: List<Specialite>, val formes: List<String>, val souscripteurs: List<Souscripteur>)

fun lireTiers(j: JSONObject) = Tiers(j.optString("id"), j.optString("nom"), j.optString("telephone"), j.optString("fax"), j.optString("email"), j.optInt("ppc"),
    j.optString("adresse"), j.optString("rccm"), j.optString("ifu"), j.optBoolean("penalites"), j.optString("date_effet"), j.optDouble("pct_penalite", 15.0),
    j.optString("code_assurance"), j.optString("raison_sociale"), j.optString("forme_juridique"), j.optString("adresse_geo"), j.optString("regime"), j.optString("division"),
    j.optDouble("frais_bon", 0.0), j.optDouble("part_fixe", 0.0), j.optDouble("plafond", 0.0), j.optInt("limite_bons"), j.optString("type_ppc"))

fun lireListeTiers(j: JSONObject): ListeTiers {
    fun <T> liste(cle: String, f: (JSONObject) -> T): List<T> { val a = j.optJSONArray(cle) ?: return emptyList(); return (0 until a.length()).map { f(a.getJSONObject(it)) } }
    return ListeTiers(j.optString("type"), liste("fiches") { lireTiers(it) }, j.optBoolean("a_suite"), j.optInt("suivant"), j.optString("recherche"),
        liste("assurances") { Specialite(it.optString("code"), it.optString("libelle").ifBlank { it.optString("code") }) },
        (j.optJSONArray("formes_juridiques")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()),
        liste("souscripteurs") { Souscripteur(it.optString("id"), it.optString("nom"), it.optString("telephone"), it.optDouble("plafond", 0.0), it.optInt("ppc"), it.optString("code_assurance")) })
}

/** Corps envoyé à SAWALI pour créer (nouveau = vrai : code vide, attribué par le serveur) ou modifier une fiche. */
fun tiersVersJson(type: String, t: Tiers, nouveau: Boolean): JSONObject = JSONObject().put("type", type).put("nouveau", nouveau).put("id", t.id).put("nom", t.nom).put("telephone", t.telephone)
    .put("fax", t.fax).put("email", t.email).put("ppc", t.ppc).put("adresse", t.adresse).put("rccm", t.rccm).put("ifu", t.ifu).put("penalites", t.penalites).put("date_effet", t.dateEffet)
    .put("pct_penalite", t.pctPenalite).put("code_assurance", t.codeAssurance).put("raison_sociale", t.raisonSociale).put("forme_juridique", t.formeJuridique).put("adresse_geo", t.adresseGeo)
    .put("regime", t.regime).put("division", t.division).put("type_ppc", t.typePpc)

/** Contrôle fait sur le téléphone AVANT l'envoi (SAWALI refait les mêmes contrôles) : texte d'erreur, ou null si la fiche est enregistrable. */
fun erreurTiers(type: String, t: Tiers): String? = when {
    t.nom.isBlank() -> "Le nom est obligatoire."
    t.nom.trim().length > 60 -> "Le nom est trop long (60 caractères au plus)."
    t.telephone.trim().length > 15 -> "Le téléphone est trop long (15 caractères au plus)."
    t.fax.trim().length > 10 -> "Le fax est trop long (10 caractères au plus)."
    t.email.isNotBlank() && !Regex("^[^@\\s']+@[^@\\s']+\\.[^@\\s']+$").matches(t.email.trim()) -> "Adresse e-mail invalide."
    t.email.trim().length > 50 -> "L'e-mail est trop long (50 caractères au plus)."
    t.ppc !in 0..100 -> "Le pourcentage de prise en charge est un entier entre 0 et 100."
    type == TYPE_PRENEUR && t.rccm.trim().length > 20 -> "Le RCCM est trop long (20 caractères au plus)."
    type == TYPE_PRENEUR && t.ifu.trim().length > 15 -> "L'IFU est trop long (15 caractères au plus)."
    t.pctPenalite !in 0.0..100.0 -> "Le pourcentage de pénalité est entre 0 et 100."
    t.dateEffet.isNotBlank() && !Regex("^\\d{4}-\\d{2}-\\d{2}$").matches(t.dateEffet.trim()) -> "Date d'effet : écrivez-la AAAA-MM-JJ (ex. 2026-01-31)."
    else -> null
}

/** Recherche sur le téléphone (sans accents ni majuscules) dans le code et le nom. */
fun tiersCorrespond(t: Tiers, recherche: String): Boolean {
    fun norm(x: String) = java.text.Normalizer.normalize(x, java.text.Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "").uppercase().replace(Regex("[^A-Z0-9]+"), " ").trim()
    val cible = norm(recherche)
    return cible.isEmpty() || norm("${t.id} ${t.nom}").contains(cible)
}

/** Montant avec séparateur de milliers (« 1 600 », « 8 000 ») comme dans les listes de Biolog. */
fun milliers(v: Double): String = String.format(java.util.Locale.FRANCE, "%,.0f", v).replace('\u202f', ' ').replace('\u00a0', ' ')

// ============================================================================ lecture JSON

private fun JSONObject.texte(cle: String) = optString(cle, "")
private fun JSONObject.entierOuNul(cle: String): Int? = if (isNull(cle) || !has(cle)) null else optInt(cle)

fun lireStatut(j: JSONObject) = StatutAppareil(j.texte("etat"), j.optBoolean("autorise"), j.texte("nom_utilisateur"), j.texte("zone"), j.texte("base"), j.texte("client_code"), j.texte("message"),
    adressesLocales(j.optJSONArray("serveurs_locaux")), j.texte("ticket_local"), lireZones(j.optJSONArray("zones")), j.optBoolean("zone_refusee"),
    lireReglages(j.optJSONObject("reglages")), j.texte("profil").ifBlank { "agent" })

/** Lot M11 : réglages du statut ; un mode inconnu redevient « auto », une adresse locale refusée (ni https, ni http privé) est ignorée. */
fun lireReglages(j: JSONObject?): Reglages? {
    if (j == null || !j.has("mode")) return null
    val mode = j.texte("mode").takeIf { it in setOf("auto", "internet", "local") } ?: "auto"
    // Lot M12 : jusqu'à 5 adresses du serveur local (liste « urls_locales » ; « url_locale » seule pour un serveur SAWALI plus ancien)
    val brutes = j.optJSONArray("urls_locales")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: listOf(j.texte("url_locale"))
    val urls = brutes.map { it.trim().trimEnd('/') }.filter { it.isNotBlank() && urlAutorisee(it) }.distinct().take(5)
    return Reglages(mode, urls)
}

/** Lot M10 : zones au choix du statut ({zone, libelle, base}) ; une ligne sans zone est ignorée, sans doublon. */
fun lireZones(a: JSONArray?): List<ZoneChoix> =
    if (a == null) emptyList() else (0 until a.length()).mapNotNull { a.optJSONObject(it) }
        .map { ZoneChoix(it.texte("zone"), it.texte("libelle").ifBlank { it.texte("zone") }, it.texte("base")) }.filter { it.zone.isNotBlank() }.distinctBy { it.zone }

/** Adresses des passerelles locales : le statut de SAWALI donne des objets {url, poste, serveur_hfsql} ; on ne garde que les adresses autorisées (https, ou http sur réseau local), sans doublon. */
fun adressesLocales(a: JSONArray?): List<String> =
    if (a == null) emptyList() else (0 until a.length()).mapNotNull { a.optJSONObject(it)?.optString("url")?.trim()?.trimEnd('/') }.filter { urlAutorisee(it) }.distinct()

/** Dernier statut gardé sur le téléphone (rien de secret : pas de ticket) et sa relecture. */
/** Lot M11 : PROFIL COMPLET de l'appareil gardé sur le téléphone (chiffré par le Keystore, voir Stockage.profilAppareil) : état, zone, base, zones au choix,
 *  réglages réseau, passerelles locales — tout ce que SAWALI a remonté, pour travailler sans Internet. Jamais le ticket (gardé à part, chiffré aussi). */
fun statutVersJson(s: StatutAppareil): String = JSONObject().put("etat", s.etat).put("autorise", s.autorise).put("nom_utilisateur", s.nomUtilisateur).put("zone", s.zone).put("base", s.base)
    .put("client_code", s.client).put("message", s.message).put("profil", s.profilAppareil)
    .put("zones", JSONArray().apply { s.zones.forEach { put(JSONObject().put("zone", it.zone).put("libelle", it.libelle).put("base", it.base)) } })
    .put("serveurs_locaux", JSONArray().apply { s.serveursLocaux.forEach { put(JSONObject().put("url", it)) } })
    .apply { s.reglages?.let { put("reglages", JSONObject().put("mode", it.mode).put("url_locale", it.urlLocale).put("urls_locales", JSONArray(it.urlsLocales))) } }.toString()

fun statutDepuisJson(texte: String): StatutAppareil? = try { if (texte.isBlank()) null else lireStatut(JSONObject(texte)) } catch (e: Exception) { null }

/** Instant d'expiration (secondes Unix) d'un ticket local, lu dans son contenu SANS vérifier la signature (la passerelle la vérifie) ; null si illisible. Sert seulement à l'affichage. */
fun expirationTicket(ticket: String?): Long? = try {
    val morceaux = (ticket ?: "").split(".")
    if (morceaux.size != 3) null else JSONObject(String(java.util.Base64.getUrlDecoder().decode(morceaux[1]), Charsets.UTF_8)).optLong("exp", 0L).takeIf { it > 0 }
} catch (e: Exception) { null }

/** « 30/11/2026 14:05 » (heure du Burkina Faso = UTC) à partir de secondes Unix. */
fun dateHeureDepuisSecondes(s: Long): String = java.time.LocalDateTime.ofEpochSecond(s, 0, ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm"))

fun lireDroits(j: JSONObject) = Droits(j.optBoolean("administrateur"), j.optBoolean("laboratoire"), j.optBoolean("voir_tous_les_recus"), j.optBoolean("caisse"), j.optBoolean("corrections"),
    j.optBoolean("consultation_seule"), j.optBoolean("tableau_de_bord"), j.optBoolean("medecins"), j.optBoolean("tiers"), j.optBoolean("registre"), j.optBoolean("journal_sql"))

fun lireRecu(j: JSONObject) = Recu(j.texte("reference"), j.texte("date_vente"), j.texte("heure"), j.texte("date_heure_iso"), j.texte("code_client"), j.texte("patient"), j.optDouble("montant", 0.0),
    j.texte("caissier"), j.optDouble("ppc", 0.0), j.optDouble("part_assure", 0.0), j.optDouble("part_assureur", 0.0), j.optInt("lignes_a_corriger", 0), j.optBoolean("a_corriger"))

fun lireLigne(j: JSONObject) = LigneRecu(j.texte("code_produit"), j.texte("designation"), j.texte("domaine"), j.texte("medecin"), j.optDouble("quantite", 0.0), j.optDouble("prix_unitaire", 0.0),
    j.optDouble("montant", 0.0), j.entierOuNul("jours_validite_propre"), j.optInt("jours_validite_effective", 0), j.optBoolean("necessite_correction"), j.texte("date_expiration"))

private fun <T> JSONArray?.liste(f: (JSONObject) -> T): List<T> = if (this == null) emptyList() else (0 until length()).map { f(getJSONObject(it)) }

fun lireListeRecus(j: JSONObject) = ListeRecus(j.texte("date"), j.optJSONArray("recus").liste(::lireRecu), j.optDouble("total_montant", 0.0), j.optBoolean("tronque"), j.texte("portee"),
    j.optInt("nombre_a_corriger", 0), j.optBoolean("consultation_seule"))

/** Booléen facultatif : absent ou null = inconnu (null). */
private fun JSONObject.booleenOuNul(cle: String): Boolean? = if (has(cle) && !isNull(cle)) optBoolean(cle) else null

fun lireInfos(j: JSONObject?) = if (j == null) InfosRecu() else InfosRecu(j.texte("vid"), j.booleenOuNul("regle"), j.booleenOuNul("vise"), if (j.has("montant_regle") && !j.isNull("montant_regle")) j.optDouble("montant_regle") else null,
    if (j.has("montant_total") && !j.isNull("montant_total")) j.optDouble("montant_total") else null)

fun lireDetail(j: JSONObject) = DetailRecu(lireRecu(j.getJSONObject("recu")), j.optJSONArray("lignes").liste(::lireLigne), j.optDouble("total", 0.0), j.entierOuNul("validite_clinique"), j.optBoolean("a_corriger"),
    lireInfos(j.optJSONObject("infos")))

fun lireRecherche(j: JSONObject) = ResultatRecherche(j.texte("numero"), j.optJSONArray("recus").liste(::lireRecu))

fun lireTableau(j: JSONObject) = TableauJour(j.texte("date"), j.optInt("nombre"), j.optDouble("total_montant", 0.0), j.optDouble("panier_moyen", 0.0),
    j.optJSONArray("par_caissier").liste { LigneCaissier(it.texte("caissier"), it.optInt("nombre"), it.optDouble("montant", 0.0)) })

fun lireSemaine(j: JSONObject) = Semaine(j.texte("fin"), j.optJSONArray("jours").liste { JourSemaine(it.texte("date"), it.optInt("nombre"), it.optDouble("montant", 0.0)) }, j.optDouble("total_montant", 0.0), j.optInt("nombre"))

// ============================================================================ formats (français, heure du Burkina Faso = UTC)

/** « 15000 » → « 15 000 F » ; décimales (virgule) seulement si le montant n'est pas entier. Espaces insécables : le montant ne se coupe jamais en fin de ligne. */
fun formaterMontant(v: Double, avecDevise: Boolean = true): String {
    val entier = v == Math.floor(v)
    val signe = if (v < 0) "-" else ""
    val abs = Math.abs(v)
    val partieEntiere = abs.toLong().toString().reversed().chunked(3).joinToString(" ").reversed()
    val texte = if (entier) partieEntiere else partieEntiere + "," + String.format(java.util.Locale.ROOT, "%.2f", abs - Math.floor(abs)).substring(2)
    return signe + texte + if (avecDevise) " F" else ""
}

/** Quantité sans décimale inutile : 2.0 → « 2 », 1.5 → « 1,5 ». */
fun formaterQuantite(q: Double): String = if (q == Math.floor(q)) q.toLong().toString() else q.toString().replace(".", ",")

/** Montant court pour les graphiques : 25 600 → « 25,6 k », 1 250 000 → « 1,3 M », 800 → « 800 ». */
fun formaterMontantCourt(v: Double): String = when {
    Math.abs(v) >= 1_000_000 -> String.format(java.util.Locale.FRANCE, "%.1f", v / 1_000_000).replace(",0", "") + " M"
    Math.abs(v) >= 1_000 -> String.format(java.util.Locale.FRANCE, "%.1f", v / 1_000).replace(",0", "") + " k"
    else -> v.toLong().toString()
}

/** « 2026-11-26 » → « 26/11 » (axe des graphiques). */
fun jourCourt(iso: String): String = try { LocalDate.parse(iso).format(DateTimeFormatter.ofPattern("dd/MM")) } catch (e: Exception) { iso }

private val FORMAT_JOUR = DateTimeFormatter.ofPattern("dd/MM/yyyy")

fun aujourdhui(): String = LocalDate.now(ZoneOffset.UTC).toString()
fun jourFr(iso: String): String = try { LocalDate.parse(iso).format(FORMAT_JOUR) } catch (e: Exception) { iso }
fun decalerJour(iso: String, jours: Long): String = try { LocalDate.parse(iso).plusDays(jours).toString() } catch (e: Exception) { iso }
/** « 2027-01-24 23:59:59 » → « 24/01/2027 23:59 » */
fun dateHeureFr(texte: String): String = if (texte.length >= 16) "${jourFr(texte.substring(0, 10))} ${texte.substring(11, 16)}" else texte

/** Mot de chaque menu avec une majuscule (règle 18) : « historique de caisse » → « Historique De Caisse ». */
fun titreMenu(t: String): String = t.split(" ").joinToString(" ") { m -> if (m.isEmpty()) m else m.substring(0, 1).uppercase() + m.substring(1) }

// ============================================================================ tri des colonnes (règle 19 : 1er clic croissant, 2e décroissant, 3e ordre d'origine ; vides toujours en dernier)

enum class ColonneTri { HEURE, PATIENT, MONTANT, CAISSIER, REFERENCE }
data class Tri(val colonne: ColonneTri? = null, val croissant: Boolean = true)

/** Prochain état du tri quand on touche une colonne. */
fun basculerTri(actuel: Tri, colonne: ColonneTri): Tri = when {
    actuel.colonne != colonne -> Tri(colonne, true)
    actuel.croissant -> Tri(colonne, false)
    else -> Tri()
}

fun trierRecus(recus: List<Recu>, tri: Tri): List<Recu> {
    val col = tri.colonne ?: return recus
    val vides = recus.filter { cle(it, col).let { k -> k is String && k.isBlank() } }
    val pleins = recus - vides.toSet()
    @Suppress("UNCHECKED_CAST")
    val trie = pleins.sortedWith(Comparator { a, b -> (cle(a, col) as Comparable<Any>).compareTo(cle(b, col)) })
    return (if (tri.croissant) trie else trie.reversed()) + vides
}

private fun cle(r: Recu, c: ColonneTri): Any = when (c) {
    ColonneTri.HEURE -> r.dateHeureIso
    ColonneTri.PATIENT -> r.patient.lowercase()
    ColonneTri.MONTANT -> r.montant
    ColonneTri.CAISSIER -> r.caissier.lowercase()
    ColonneTri.REFERENCE -> r.reference
}


/** Nombre tapé par la personne : espaces (même insécables) retirés, virgule acceptée ; `null` si ce n'est pas un nombre positif ou nul. */
fun lireNombreSaisi(t: String?): Double? = t?.replace(Regex("[\\s\u00A0\u202F]"), "")?.replace(',', '.')?.toDoubleOrNull()?.takeIf { it >= 0 && !it.isNaN() && !it.isInfinite() }

/** Nombre rendu à la saisie : sans décimales s'il est entier (12000), sinon deux décimales (12000.50). */
fun formaterNombreSaisi(v: Double): String = if (Math.abs(v - Math.round(v)) < 0.005) Math.round(v).toString() else String.format(java.util.Locale.US, "%.2f", v)


// ============================================================================ lot M16 : Registre des prestations (SAWALI lot 514)
/** Une ligne du registre : une prestation d'un reçu avec son prestataire (code = Realisé_par, identité = « Nom Prénoms (Titre) »). */
data class LigneRegistre(val reference: String, val date: String, val codeProduit: String, val produit: String, val quantite: Double, val prix: Double, val montant: Double, val domaine: String,
                         val codePrestataire: String, val identitePrestataire: String, val prestataire: String, val patient: String, val dossier: String, val partAssure: Double, val partAssureur: Double,
                         val codeClient: String = "") {
    /** Clé d'une ligne dans la sélection (A_Acheté n'a pas de numéro de ligne : reçu + produit + prestataire actuel). */
    val cle: String get() = "$reference|$codeProduit|$codePrestataire|$identitePrestataire"
}

data class MedecinChoix(val code: String, val identite: String, val actif: Boolean)

/** Une page du registre : lignes, « d'autres reçus suivent ? », et (première page) médecins et domaines des filtres. */
data class PageRegistre(val lignes: List<LigneRegistre>, val suivant: Int, val aSuite: Boolean, val recusLus: Int, val medecins: List<MedecinChoix>, val domaines: List<Specialite>,
                      val souscripteurs: List<Specialite> = emptyList())

fun lireLigneRegistre(j: JSONObject) = LigneRegistre(j.optString("reference"), j.optString("date"), j.optString("code_produit"), j.optString("produit"), j.optDouble("quantite"), j.optDouble("prix"), j.optDouble("montant"),
    j.optString("domaine"), j.optString("code_prestataire"), j.optString("identite_prestataire"), j.optString("prestataire"), j.optString("patient"), j.optString("dossier"), j.optDouble("part_assure"), j.optDouble("part_assureur"), j.optString("code_client"))

fun lirePageRegistre(j: JSONObject): PageRegistre {
    fun <T> liste(cle: String, f: (JSONObject) -> T): List<T> { val a = j.optJSONArray(cle) ?: return emptyList(); return (0 until a.length()).map { f(a.getJSONObject(it)) } }
    return PageRegistre(liste("lignes") { lireLigneRegistre(it) }, j.optInt("suivant"), j.optBoolean("a_suite"), j.optInt("recus_lus"),
        liste("medecins") { MedecinChoix(it.optString("code"), it.optString("identite"), it.optBoolean("actif", true)) }, liste("domaines") { Specialite(it.optString("code"), it.optString("libelle")) },
        liste("souscripteurs") { Specialite(it.optString("code"), it.optString("libelle")) })
}

/** Lot M16.1 : une requête SQL du journal du super-administrateur (heure UTC = heure du Burkina Faso). */
data class RequeteSqlJournal(val quand: String, val sql: String, val etat: String, val ok: Boolean?, val machine: String, val par: String, val message: String) {
    /** « 05/12/2026 10:02:11 » à partir de l'horodatage ISO du serveur. */
    val quandAffiche: String get() = runCatching { java.time.OffsetDateTime.parse(quand).withOffsetSameInstant(ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss")) }.getOrDefault(quand)
}

fun lireJournalSql(j: JSONObject): List<RequeteSqlJournal> {
    val a = j.optJSONArray("requetes") ?: return emptyList()
    return (0 until a.length()).map { val o = a.getJSONObject(it); RequeteSqlJournal(o.optString("quand"), o.optString("sql"), o.optString("etat"), if (o.isNull("ok")) null else o.optBoolean("ok"), o.optString("machine"), o.optString("par"), o.optString("message")) }
}

/** Filtre « sans prestataire » (même valeur que le serveur). */
const val SANS_PRESTATAIRE = "__sans__"

/** Tout l'état du registre (filtres, lignes lues, sélection) : un seul objet dans l'état de l'application. */
data class RegistreUi(
    val debut: String = LocalDate.now().toString(), val fin: String = LocalDate.now().toString(),
    val patient: String = "", val recu: String = "", val medecin: String = "", val domaine: String = "", val client: String = "",
    val lignes: List<LigneRegistre> = emptyList(), val suivant: Int = 0, val aSuite: Boolean = false, val lu: Boolean = false,
    val medecins: List<MedecinChoix> = emptyList(), val domaines: List<Specialite> = emptyList(), val souscripteurs: List<Specialite> = emptyList(),
    val criteresOuverts: Boolean = true,            // bloc des critères : replié dès que la recherche est lancée (plus de place pour les résultats)
    val selection: Set<String> = emptySet(), val correction: Boolean = false,
    val vue: String = "pieces")                       // lot M20 : « pieces » = une ligne par reçu / facture (n° de pièce, date, dossier, patient, montant) ; « lignes » = prestations (corrections)

/** Dates « AAAA-MM-JJ » valides, fin après début, 31 jours au plus (limite du serveur). Rend le message d'erreur ou null. */
fun erreurPeriodeRegistre(debut: String, fin: String): String? {
    val d = runCatching { LocalDate.parse(debut.trim()) }.getOrNull(); val f = runCatching { LocalDate.parse(fin.trim()) }.getOrNull()
    return when {
        d == null || f == null -> "Dates invalides : écrivez-les « AAAA-MM-JJ »."
        f.isBefore(d) -> "La date de fin est avant la date de début."
        java.time.temporal.ChronoUnit.DAYS.between(d, f) > 31 -> "La période est limitée à 31 jours."
        else -> null
    }
}

/** Période prédéfinie : « Aujourd'hui », « Hier », « 7 derniers jours », « Mois en cours » → (début, fin) « AAAA-MM-JJ ». */
fun periodeRegistre(nom: String, aujourdhui: LocalDate = LocalDate.now()): Pair<String, String> = when (nom) {
    "Hier" -> aujourdhui.minusDays(1).let { it.toString() to it.toString() }
    "7 derniers jours" -> aujourdhui.minusDays(6).toString() to aujourdhui.toString()
    "Mois en cours" -> aujourdhui.withDayOfMonth(1).toString() to aujourdhui.toString()
    else -> aujourdhui.toString() to aujourdhui.toString()
}
val PERIODES_REGISTRE = listOf("Aujourd'hui", "Hier", "7 derniers jours", "Mois en cours")
