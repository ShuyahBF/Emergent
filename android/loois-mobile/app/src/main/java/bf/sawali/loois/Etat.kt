package bf.sawali.loois

import android.app.Application
import android.os.Build
import android.provider.Settings
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.util.UUID

/** Écrans de l'application. */
enum class Ecran { DEMARRAGE, ATTENTE_AUTORISATION, CHOIX_ZONE, CONNEXION, MENU, HISTORIQUE, DETAIL, CORRECTIONS, TABLEAU, RAPIDE, PARAMETRES, POINTAGE, MEDECINS, TIERS, REGISTRE, JOURNAL_SQL, DOCUMENTS, REIMPRESSION }   // MEDECINS : lot M14 ; POINTAGE : lot M9 ; CHOIX_ZONE : lot M10

/** Tout ce que l'interface affiche (un seul objet : l'écran se redessine quand il change). */
data class UiEtat(
    val ecran: Ecran = Ecran.DEMARRAGE,
    val enCours: Boolean = false,
    val message: String? = null,                  // message bref (toast) ; l'écran l'affiche puis l'efface
    val serveur: String = "verification",         // verification, actif, lent, injoignable
    val modeAffiche: String = "",                 // « Internet (SQL distantes) » ou « Réseau local »
    val appareilId: String = "",
    val statut: StatutAppareil? = null,
    val messageAttente: String = "",
    val utilisateur: Utilisateur? = null,
    val droits: Droits? = null,
    val jour: String = aujourdhui(),
    val caissierFiltre: String = "",
    val historique: ListeRecus? = null,
    val corrections: ListeRecus? = null,
    val seulementACorriger: Boolean = true,
    val detail: DetailRecu? = null,
    val editRegle: Boolean? = null,                   // lot M6 : « Réglé » modifié à l'écran, non enregistré (null = inchangé)
    val editVise: Boolean? = null,                    // « Visé » modifié à l'écran, non enregistré
    val editDate: String? = null,                    // lot M8 : nouvelle date de vente « AAAA-MM-JJ », non enregistrée (jamais après aujourd'hui)
    val editPartAssure: String? = null,               // lot M7 : part assuré saisie (texte), non enregistrée ; la part assureur en est DÉDUITE (total − part)
    val editPartAssureur: String? = null,
    val confirmerModif: Boolean = false,              // fenêtre de confirmation avant d'écrire dans la base du client
    val retourReimpression: Ecran = Ecran.REGISTRE,    // lot M19.3 : écran d'où l'on est venu dans « Réimprimer un reçu » (Registre ou Historique)
    val recherche: String = "",                       // numéro de reçu tapé (lot M5)
    val resultatsRecherche: List<Recu>? = null,       // plusieurs reçus finissent par ces chiffres : on les propose
    val tableau: TableauJour? = null,                 // tableau de bord du jour
    val semaine: Semaine? = null,                     // 7 derniers jours (chargés à part : le jour s'affiche d'abord)
    val semaineEnCours: Boolean = false,
    val profil: ProfilZone = ProfilZone(),            // mémorisé pour la zone de l'appareil : identifiant, méthodes rapides, méthode préférée (jamais de mot de passe)
    val rapide: List<LiaisonRapide> = emptyList(),    // connexions rapides activées (liste de SAWALI)
    val configRapide: ConfigRapide? = null,
    val retourDetail: Ecran = Ecran.HISTORIQUE,
    val retourPointage: Ecran = Ecran.CONNEXION,     // lot M9 : écran d'où l'on a ouvert le pointage (sans compte Loois)
    val selection: String? = null,                // reçu sélectionné (orange, règle 3)
    val tri: Tri = Tri(),
    val urlSawali: String = "",
    val urlLocale: String = "",
    val mode: String = "auto",
    val serveursLocaux: List<String> = emptyList(),   // passerelles locales du client, reçues de SAWALI (rien à saisir)
    val ticketExpire: String = "",                    // « 30/11/2026 14:05 » : fin de l'accès sans Internet
    val medecins: ListeMedecins? = null,              // lot M14 : médecins lus (table MédecinT)
    val rechercheMedecin: String = "",
    val medecinsActifsSeulement: Boolean = false,
    val ficheMedecin: Medecin? = null,                // fiche ouverte (id vide = nouveau médecin)
    val tiers: Map<String, ListeTiers> = emptyMap(),   // lot M15 : listes lues (clés « assurance » et « preneur »)
    val typeTiers: String = TYPE_ASSURANCE,            // onglet affiché
    val rechercheTiers: String = "",
    val ficheTiers: Tiers? = null,                    // fiche ouverte
    val registre: RegistreUi? = null,                 // lot M16 : Registre des prestations (filtres, lignes lues, sélection)
    val journalSql: List<RequeteSqlJournal>? = null,  // lot M16.1 : journal des requêtes SQL (super-administrateur)
    val ficheTiersNouveau: Boolean = false,           // vrai = création (le code est saisi), faux = modification
    val documents: DocumentsUi = DocumentsUi(),       // lot M17 : documents de caisse sur une période (Excel / PDF), jours sans facture
    val zoneConfirmee: Boolean = false,               // lot M10 : la zone a été choisie pour cette ouverture de l'application (téléphone à plusieurs zones)
)

/**
 * Logique de l'application : enregistrement de l'appareil, statut (Autorisé / Interdit), connexion de l'utilisateur, Historique de Caisse, Corrections de reçus.
 * Les appels réseau passent par `appel` : Internet (SQL distantes via SAWALI) si une connexion Internet est détectée, sinon l'adresse du serveur local définie dans les paramètres.
 */
class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val stockage = Stockage(app)
    private val api = ClientApi(stockage)
    private val _etat = MutableStateFlow(UiEtat(urlSawali = stockage.urlSawali, urlLocale = stockage.urlLocale, mode = stockage.mode, appareilId = stockage.appareilId,
        serveursLocaux = stockage.serveursLocaux, ticketExpire = expirationTicket(stockage.ticketLocal)?.let { dateHeureDepuisSecondes(it) } ?: "",
        documents = DocumentsUi(maxHistorique = stockage.joursMaxHistorique, maxSansFacture = stockage.joursMaxSansFacture)))
    val etat: StateFlow<UiEtat> = _etat.asStateFlow()

    companion object {
        /** Tests de l'interface : empêche tout appel réseau au démarrage (sinon chaque test s'enregistrerait auprès de SAWALI). Jamais modifié par l'application. */
        @JvmStatic internal var sansDemarrageReseau = false
    }

    init { if (!sansDemarrageReseau) demarrer() }

    private fun maj(f: (UiEtat) -> UiEtat) = _etat.update(f)

    /** Pour les tests de l'interface : impose un état (jamais utilisé par l'application). */
    internal fun forcerEtat(e: UiEtat) { _etat.value = e }
    fun messageAffiche() = maj { it.copy(message = null) }
    fun dire(m: String) = maj { it.copy(message = m) }

    // ------------------------------------------------------------------------------------------------------------ réseau : Internet ou serveur local
    /** Adresses des passerelles locales à essayer : celle saisie à la main (Paramètres), puis celles reçues de SAWALI ; sans doublon. */
    // Lot M12 : « urlLocale » peut contenir jusqu'à 5 adresses (une par ligne), réglées par le super-administrateur dans SAWALI, essayées dans l'ordre
    private fun basesLocales(): List<String> = (stockage.urlLocale.split("\n") + stockage.serveursLocaux).map { it.trim().trimEnd('/') }.filter { it.isNotEmpty() && urlAutorisee(it) }.distinct()

    /** Adresses à essayer, dans l'ordre, selon le mode choisi et la connexion détectée : Internet (SAWALI, SQL distantes) si Internet est détecté, sinon les passerelles locales. */
    private fun bases(): List<String> {
        val internet = stockage.urlSawali
        val locales = basesLocales()
        return when (stockage.mode) {
            "internet" -> listOf(internet)
            "local" -> if (locales.isEmpty()) throw ErreurReseau("Aucun serveur local connu (SAWALI les fournit quand l'appareil est autorisé ; ou saisissez-en un dans les Paramètres).") else locales
            else -> if (internetDisponible(getApplication())) listOf(internet) + locales else locales + internet
        }
    }

    private fun etiquetteMode(base: String): String =
        if (api.estServeurLocal(base)) "Réseau local · ${base.removePrefix("http://").removePrefix("https://")}" else "Internet · SQL distantes"

    private suspend fun <T> appel(bloc: suspend (String) -> T): T {
        var derniere: Exception? = null
        for (base in bases()) {
            try {
                val r = bloc(base)
                maj { it.copy(modeAffiche = etiquetteMode(base)) }
                return r
            } catch (e: ErreurReseau) { derniere = e }      // réseau en panne : on tente l'adresse suivante ; les erreurs du serveur (ErreurApi) remontent telles quelles
        }
        throw derniere ?: ErreurReseau("Serveur injoignable.")
    }

    /** Fonctions réservées à SAWALI (enregistrement, statut) : jamais envoyées à une passerelle locale. */
    private suspend fun <T> appelSawali(bloc: suspend (String) -> T): T {
        val r = bloc(stockage.urlSawali)
        maj { it.copy(modeAffiche = etiquetteMode(stockage.urlSawali)) }
        return r
    }

    /** Traduit une erreur en message pour l'utilisateur ; une session expirée ramène à la connexion, un appareil interdit à l'écran d'attente. */
    private fun gerer(e: Exception) {
        when {
            e is ErreurApi && e.code == 401 && (e.message ?: "").contains("Ticket local", true) -> { api.session = null; maj { it.copy(ecran = Ecran.ATTENTE_AUTORISATION, utilisateur = null, droits = null, messageAttente = e.message ?: "", message = e.message) } }   // ticket de 72 h expiré : Internet requis une fois
            e is ErreurApi && e.code == 401 && api.session != null -> { api.session = null; maj { it.copy(ecran = Ecran.CONNEXION, utilisateur = null, droits = null, message = "Session expirée : reconnectez-vous.") } }
            e is ErreurApi && e.code == 403 && (e.message ?: "").contains("interdit", true) -> { api.session = null; maj { it.copy(ecran = Ecran.ATTENTE_AUTORISATION, messageAttente = e.message ?: "", message = e.message) } }
            else -> dire(e.message ?: "Erreur inattendue.")
        }
    }

    // ------------------------------------------------------------------------------------------------------------ démarrage, enregistrement, statut
    fun demarrer() {
        viewModelScope.launch {
            verifierServeur()
            if (stockage.jeton == null) enregistrer() else rafraichirStatut()
        }
    }

    /** « Serveur actif » / « lent » / « injoignable » (comme la page de connexion de SAWALI). */
    fun verifierServeur() {
        viewModelScope.launch {
            maj { it.copy(serveur = "verification") }
            val debut = System.currentTimeMillis()
            try {
                // SAWALI : /api/version ; passerelle locale : /api/android/ping
                appel { base -> api.appeler(base, if (api.estServeurLocal(base)) "/api/android/ping" else "/api/version", methode = "GET", avecSession = false, delaiConnexionMs = 6_000, delaiLectureMs = 8_000) }
                val ms = System.currentTimeMillis() - debut
                maj { it.copy(serveur = if (ms > 2500) "lent" else "actif") }
            } catch (e: Exception) { maj { it.copy(serveur = "injoignable") } }
        }
    }

    private fun identifiantAndroid(): String {
        val brut = Settings.Secure.getString(getApplication<Application>().contentResolver, Settings.Secure.ANDROID_ID)
        return if (brut != null && brut.length >= 8) brut else "LM-" + UUID.randomUUID().toString().replace("-", "")
    }

    /** Premier lancement : SAWALI crée la fiche de l'appareil « Interdit » et rend son jeton secret (une seule fois). */
    fun enregistrer() {
        viewModelScope.launch {
            maj { it.copy(enCours = true) }
            try {
                val corps = JSONObject().put("android_id", identifiantAndroid()).put("modele", "${Build.MANUFACTURER} ${Build.MODEL}".take(80)).put("version_app", BuildConfig.VERSION_NAME)
                val r = appelSawali { base -> api.appeler(base, "/api/android/appareil/enregistrer", corps, avecSession = false) }
                stockage.jeton = r.getString("jeton")
                stockage.appareilId = r.optString("appareil_id")
                appliquerStatut(lireStatut(r), r.optString("appareil_id"))
            } catch (e: ErreurApi) {
                maj { it.copy(ecran = Ecran.ATTENTE_AUTORISATION, messageAttente = e.message ?: "", message = e.message) }
            } catch (e: Exception) { gererDemarrage(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Demande à SAWALI l'état de l'appareil (Autorisé / Interdit) : l'IP vue par le serveur est notée ; rend zone, base et nom d'utilisateur quand l'accès est autorisé. */
    fun rafraichirStatut() {
        viewModelScope.launch {
            maj { it.copy(enCours = true) }
            try {
                val r = appelSawali { base -> api.appeler(base, "/api/android/appareil/statut", JSONObject().put("version_app", BuildConfig.VERSION_NAME), avecSession = false) }
                appliquerStatut(lireStatut(r), stockage.appareilId)
            } catch (e: ErreurApi) {
                if (e.code == 401) { stockage.oublierAppareil(); enregistrer() } else maj { it.copy(ecran = Ecran.ATTENTE_AUTORISATION, messageAttente = e.message ?: "", message = e.message) }
            } catch (e: ErreurReseau) {
                // Pas de SAWALI joignable : si l'appareil a déjà été autorisé et connaît une passerelle locale (ticket de 72 h), on continue SANS Internet
                if (!demarrerHorsInternet()) gererDemarrage(e)
            } catch (e: Exception) { gererDemarrage(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Démarre avec le dernier statut connu quand SAWALI est injoignable. Rend faux si ce n'est pas possible (jamais autorisé, ticket absent ou expiré, aucune passerelle connue). */
    private fun demarrerHorsInternet(): Boolean {
        // Lot M11 : sans Internet, il faut le PROFIL CHIFFRÉ de l'appareil (remonté par SAWALI à la dernière connexion) ; absent ou illisible = aucune connexion
        val s = statutDepuisJson(stockage.dernierStatut)
        if (s == null) {
            maj { it.copy(ecran = Ecran.ATTENTE_AUTORISATION, messageAttente = MESSAGE_SANS_PROFIL, message = MESSAGE_SANS_PROFIL) }
            return true
        }
        val exp = expirationTicket(stockage.ticketLocal)
        if (!s.autorise || exp == null || exp * 1000 <= System.currentTimeMillis() || basesLocales().isEmpty()) return false
        // Hors connexion : la zone est celle du profil gardé (le ticket local ne vaut que pour elle) : pas d'écran de choix
        maj { it.copy(statut = s, profil = profilDe(s, s.zone), zoneConfirmee = true, ecran = if (it.ecran == Ecran.DEMARRAGE || it.ecran == Ecran.ATTENTE_AUTORISATION) Ecran.CONNEXION else it.ecran, messageAttente = "",
            message = "Sans Internet : accès par le réseau local (ticket valable jusqu'au ${dateHeureDepuisSecondes(exp)}).") }
        verifierServeur()
        return true
    }

    private fun gererDemarrage(e: Exception) = maj { it.copy(ecran = if (it.ecran == Ecran.DEMARRAGE) Ecran.ATTENTE_AUTORISATION else it.ecran, messageAttente = e.message ?: "", message = e.message) }

    private fun appliquerStatut(s: StatutAppareil, id: String) {
        // Mémorise de quoi travailler sans Internet : adresses des passerelles locales, ticket local (chiffré) et dernier statut (zone, base) ; un appareil interdit n'en garde rien
        stockage.serveursLocaux = if (s.autorise) s.serveursLocaux else emptyList()
        stockage.ticketLocal = if (s.autorise) s.ticketLocal else null
        stockage.dernierStatut = statutVersJson(s)
        // Lot M10 : zone refusée par SAWALI, ou appareil repassé en zone unique : on oublie la zone choisie (retour à la zone principale)
        if (s.zoneRefusee || (s.autorise && s.zones.isEmpty())) stockage.zoneChoisie = ""
        // Mémorisation PAR ZONE : dès que la zone est connue, on retrouve son identifiant, ses méthodes rapides et ses réglages réseau
        if (s.autorise && s.zone.isNotBlank()) maj { it.copy(profil = profilDe(s, s.zone)) }
        // Lot M11 : réglages réseau décidés par le super-administrateur dans SAWALI (le téléphone ne les modifie plus)
        if (s.autorise) s.reglages?.let { r -> val urls = r.urlsLocales.joinToString("\n"); stockage.mode = r.mode; stockage.urlLocale = urls; maj { it.copy(mode = r.mode, urlLocale = urls) } }
        maj { it.copy(serveursLocaux = stockage.serveursLocaux, ticketExpire = expirationTicket(stockage.ticketLocal)?.let { x -> dateHeureDepuisSecondes(x) } ?: "") }
        mettreAJourStatut(s, id)
    }

    private fun mettreAJourStatut(s: StatutAppareil, id: String) = maj {
        it.copy(statut = s, appareilId = id, messageAttente = s.message, ecran = ecranApresStatut(it.ecran, s, it.zoneConfirmee))
    }

    // ------------------------------------------------------------------------------------------------------------ lot M10 : choix de la zone au lancement
    /** Zone choisie : mémorisée (dernière zone proposée en premier au prochain lancement), session fermée, statut relu pour CETTE zone (base, passerelles, profil). */
    fun choisirZone(zone: String) {
        stockage.zoneChoisie = zone
        api.session = null
        maj { it.copy(zoneConfirmee = true, utilisateur = null, droits = null, historique = null, corrections = null, detail = null, tableau = null, semaine = null, selection = null, medecins = null, ficheMedecin = null, tiers = emptyMap(), ficheTiers = null, registre = null) }
        rafraichirStatut()
    }

    /** Revient à l'écran « Choisir la zone » (bouton « Changer de zone ») : l'utilisateur est déconnecté. */
    fun changerZone() {
        api.session = null
        maj { it.copy(zoneConfirmee = false, ecran = Ecran.CHOIX_ZONE, utilisateur = null, droits = null, historique = null, corrections = null, detail = null, tableau = null, semaine = null, selection = null, medecins = null, ficheMedecin = null, tiers = emptyMap(), ficheTiers = null, registre = null) }
    }

    /** Zone mise en avant à l'écran de choix : la dernière choisie si elle est encore permise, sinon la zone principale. */
    fun zoneProposee(): String = zoneProposee(_etat.value.statut, stockage.zoneChoisie)

    // ------------------------------------------------------------------------------------------------------------ connexion de l'utilisateur
    fun connecter(login: String, motDePasse: String, memoriser: Boolean = true) {
        if (login.isBlank() || motDePasse.isEmpty()) { dire("Saisissez l'identifiant et le mot de passe."); return }
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… vérification de l'identifiant en cours") }
            try {
                val r = appel { base -> api.appeler(base, "/api/android/connexion", JSONObject().put("login", login.trim()).put("mot_de_passe", motDePasse), avecSession = false) }
                ouvrirSession(r, "Connecté : ${r.getJSONObject("utilisateur").optString("login")}")
                // Mémorisation PAR ZONE : seul l'identifiant est gardé (jamais le mot de passe) ; case décochée = on l'oublie
                val zone = zone()
                if (zone.isNotBlank()) { stockage.modifierProfil(cleP(zone)) { it.copy(login = if (memoriser) login.trim() else "") }; maj { it.copy(profil = profilCourant(zone)) } }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Ouvre la session à partir de la réponse du serveur (mot de passe ou connexion rapide : même réponse). */
    private fun ouvrirSession(r: JSONObject, message: String) {
        api.session = r.getString("session")
        val u = r.getJSONObject("utilisateur")
        maj { it.copy(ecran = Ecran.MENU, utilisateur = Utilisateur(u.optString("login"), u.optString("groupe"), u.optString("espace")), droits = lireDroits(r.getJSONObject("droits")),
            message = message, historique = null, corrections = null, detail = null, selection = null, tableau = null, semaine = null, rapide = emptyList()) }
    }

    private fun zone(): String = _etat.value.statut?.zone ?: ""

    /** Lot M13 : clé sous laquelle le profil et le secret biométrique sont gardés (commune à toutes les zones pour un super-administrateur). */
    private fun cleP(zone: String) = cleProfil(_etat.value.statut, zone)

    /** Lot M13 : profil mémorisé. Première fois sous la clé commune d'un super-administrateur : on reprend ce que la zone en cours avait déjà (rien n'est à réactiver). */
    private fun profilDe(statut: StatutAppareil?, zone: String): ProfilZone {
        val k = cleProfil(statut, zone)
        var p = stockage.profil(k)
        if (k != zone && p == ProfilZone()) { val ancien = profilCourant(zone); if (ancien != ProfilZone()) { stockage.enregistrerProfil(k, ancien); p = ancien } }
        return p
    }
    private fun profilCourant(zone: String) = profilDe(_etat.value.statut, zone)

    // ------------------------------------------------------------------------------------------------------------ connexion rapide (biométrie, Google, clé d'accès)
    private suspend fun configRapide(): ConfigRapide {
        _etat.value.configRapide?.let { return it }
        val c = lireConfigRapide(appelSawali { base -> api.appeler(base, "/api/android/rapide/config", null, "GET", avecSession = false) })
        maj { it.copy(configRapide = c) }
        return c
    }

    /** Exécute une opération de connexion rapide : toast « Patientez… », annulation = simple message, erreur serveur traduite. */
    private fun rapideOperation(attente: String, bloc: suspend () -> Unit) {
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… $attente") }
            try { bloc() } catch (e: ErreurRapide) { dire(e.message ?: "Opération annulée.") } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** CONNEXION RAPIDE depuis l'écran de connexion (Internet requis : SAWALI vérifie la preuve). */
    fun connecterRapide(methode: String, activite: FragmentActivity) {
        val zone = zone(); val p = profilCourant(zone)
        rapideOperation("connexion rapide en cours") {
            val corps = JSONObject().put("methode", methode).put("login", p.login)
            when (methode) {
                "biometrie" -> {
                    // Lot M13 : super-administrateur = secret commun à toutes les zones ; une activation faite avant (clé propre à la zone) reste utilisable
                    val cleB = cleP(zone)
                    var cleUtilisee = cleB; var stocke = stockage.secretBiometrique(cleB, p.login)
                    if (stocke == null && cleB != zone) { stocke = stockage.secretBiometrique(zone, p.login); cleUtilisee = zone }
                    corps.put("secret", Biometrie.dechiffrer(activite, cleUtilisee, p.login, stocke ?: throw ErreurRapide("Connexion biométrique non activée sur ce téléphone.")))
                }
                "google" -> corps.put("id_token", Identites.jetonGoogle(activite, configRapide().googleClientId.ifBlank { throw ErreurRapide("La connexion par Google n'est pas configurée sur SAWALI.") }))
                "cle" -> {
                    val o = appelSawali { b -> api.appeler(b, "/api/android/rapide/cle/options-connexion", JSONObject().put("login", p.login), avecSession = false) }
                    val rep = Identites.signerCle(activite, o.getJSONObject("options").toString())
                    corps.put("challenge_id", o.getString("challenge_id")).put("credential", JSONObject(rep))
                }
                else -> throw ErreurRapide("Méthode inconnue.")
            }
            val r = appelSawali { b -> api.appeler(b, "/api/android/rapide/connexion", corps, avecSession = false) }
            ouvrirSession(r, "Connecté (${libelleMethode(methode)}) : ${r.getJSONObject("utilisateur").optString("login")}")
            stockage.modifierProfil(cleP(zone)) { it.copy(preferee = methode) }
            maj { it.copy(profil = profilCourant(zone)) }
        }
    }

    /** Liste des connexions rapides activées + ce que SAWALI propose (Google configuré ?). */
    fun chargerRapide() = rapideOperation("lecture des connexions rapides") {
        val liste = lireLiaisons(appelSawali { b -> api.appeler(b, "/api/android/rapide/liste", null, "GET") })
        configRapide()
        maj { it.copy(rapide = liste, message = null) }
    }

    private fun apresActivation(zone: String, methode: String, message: String) {
        stockage.modifierProfil(cleP(zone)) { it.copy(login = _etat.value.utilisateur?.login ?: it.login, methodes = it.methodes + methode, preferee = it.preferee.ifBlank { methode }) }
        maj { it.copy(profil = profilCourant(zone), message = message) }
    }

    fun activerBiometrie(activite: FragmentActivity) {
        if (!Biometrie.disponible(activite)) { dire("Aucune empreinte ni aucun visage n'est enregistré sur ce téléphone (Réglages Android → Sécurité)."); return }
        val zone = zone(); val login = _etat.value.utilisateur?.login ?: return
        rapideOperation("activation de la connexion biométrique") {
            val r = appelSawali { b -> api.appeler(b, "/api/android/rapide/biometrie/activer", JSONObject()) }
            val cleB = cleP(zone)                                                       // lot M13 : clé commune à toutes les zones pour un super-administrateur
            try { stockage.ecrireSecretBiometrique(cleB, login, Biometrie.chiffrer(activite, cleB, login, r.getString("secret"))) }
            catch (e: Exception) { try { appelSawali { b -> api.appeler(b, "/api/android/rapide/${r.getString("id")}", null, "DELETE") } } catch (_: Exception) { }; throw e }     // annulé : rien ne reste chez SAWALI
            apresActivation(zone, "biometrie", "Connexion biométrique activée.")
            chargerRapide()
        }
    }

    fun activerGoogle(activite: FragmentActivity) {
        val zone = zone()
        rapideOperation("liaison du compte Google") {
            val cfg = configRapide()
            if (!cfg.google || cfg.googleClientId.isBlank()) throw ErreurRapide("La connexion par Google n'est pas encore configurée sur SAWALI (l'administrateur doit saisir le client Google).")
            val jeton = Identites.jetonGoogle(activite, cfg.googleClientId)
            val r = appelSawali { b -> api.appeler(b, "/api/android/rapide/google/activer", JSONObject().put("id_token", jeton)) }
            apresActivation(zone, "google", "Compte Google lié : ${r.optString("detail")}")
            chargerRapide()
        }
    }

    fun activerCle(activite: FragmentActivity) {
        val zone = zone()
        // Lot M13.1 : « Réactiver » (une clé d'accès existe déjà) = la nouvelle REMPLACE l'ancienne ; sans cela SAWALI « excluait » la clé présente et Android refusait
        // de la recréer (« One of the excluded credentials exists on the local device [TYPE_INVALID_STATE_ERROR] »)
        val remplacer = _etat.value.rapide.any { it.methode == "cle" }
        rapideOperation("création de la clé d'accès") {
            val o = appelSawali { b -> api.appeler(b, "/api/android/rapide/cle/options", JSONObject().put("remplacer", remplacer)) }
            val rep = Identites.creerCle(activite, o.getJSONObject("options").toString())
            appelSawali { b -> api.appeler(b, "/api/android/rapide/cle/activer", JSONObject().put("challenge_id", o.getString("challenge_id")).put("credential", JSONObject(rep)).put("nom", android.os.Build.MODEL ?: "").put("remplacer", remplacer)) }
            apresActivation(zone, "cle", "Clé d'accès enregistrée.")
            chargerRapide()
        }
    }

    /** Retire une connexion rapide (chez SAWALI et sur ce téléphone). */
    fun retirerRapide(l: LiaisonRapide) {
        val zone = zone(); val login = _etat.value.utilisateur?.login ?: ""
        rapideOperation("retrait de la connexion rapide") {
            appelSawali { b -> api.appeler(b, "/api/android/rapide/${l.id}", null, "DELETE") }
            if (l.methode == "biometrie") { for (k in setOf(cleP(zone), zone)) { Biometrie.oublier(k, login); stockage.ecrireSecretBiometrique(k, login, null) } }
            stockage.modifierProfil(cleP(zone)) { it.copy(methodes = it.methodes - l.methode, preferee = if (it.preferee == l.methode) "" else it.preferee) }
            maj { it.copy(profil = profilCourant(zone), message = "Connexion rapide retirée.") }
            chargerRapide()
        }
    }

    /** Oublie tout ce que le téléphone a mémorisé pour la zone (identifiant, méthodes, réglages réseau) ; les liaisons chez SAWALI se retirent dans « Connexion Rapide ». */
    fun oublierProfil() {
        val zone = zone(); if (zone.isBlank()) return
        val p = profilCourant(zone)
        if (p.login.isNotBlank()) { for (k in setOf(cleP(zone), zone)) { Biometrie.oublier(k, p.login); stockage.ecrireSecretBiometrique(k, p.login, null) } }
        stockage.enregistrerProfil(cleP(zone), ProfilZone())
        maj { it.copy(profil = ProfilZone(), message = if (cleP(zone) != zone) "Mémorisation du super-administrateur effacée (toutes les zones)." else "Mémorisation de la zone /$zone effacée.") }
    }

    fun deconnecter() { api.session = null; maj { it.copy(ecran = Ecran.CONNEXION, utilisateur = null, droits = null, historique = null, corrections = null, detail = null, tableau = null, semaine = null, selection = null, message = "Déconnecté.") } }

    // ------------------------------------------------------------------------------------------------------------ navigation
    fun aller(e: Ecran) = maj { it.copy(ecran = e) }
    // ------------------------------------------------------------------------------------------------------------ lot M17 : documents de caisse sur une période (SAWALI lot 582)
    private fun majDocuments(f: (DocumentsUi) -> DocumentsUi) = maj { it.copy(documents = f(it.documents)) }
    fun documentsChoix(debut: String? = null, fin: String? = null, nature: String? = null, format: String? = null, methode: String? = null, critere: String? = null) =
        majDocuments { it.copy(debut = debut ?: it.debut, fin = fin ?: it.fin, nature = nature ?: it.nature, format = format ?: it.format, methode = methode ?: it.methode, critere = critere ?: it.critere) }

    /**
     * Génère le document (historique des pièces, ou jours sans facture) : la période est lue par TRANCHES (7 jours de pièces, 15 jours de comptes) pour qu'aucune réponse ne soit trop longue,
     * puis le fichier Excel ou PDF est fabriqué sur le téléphone et enregistré tout seul dans Téléchargements / Loois. À la fin, la procédure de mise à jour des jours sans reçus est rappelée.
     * Ces lectures passent par SAWALI (Internet) : la passerelle locale ne les connaît pas encore.
     */
    fun genererDocument(sansFacture: Boolean, reprise: JSONObject? = null) {
        // Lot M22.5 — reprise : période, nature et format sont ceux de la préparation déjà lancée
        val d0 = if (reprise == null) _etat.value.documents else _etat.value.documents.copy(
            debut = reprise.optString("debut"), fin = reprise.optString("fin"), nature = reprise.optString("nature"), format = reprise.optString("format"), methode = "fin")
        val refus = refusPeriode(d0.debut, d0.fin, if (sansFacture) d0.maxSansFacture else d0.maxHistorique)
        if (refus != null) { dire(refus); return }
        if (_etat.value.enCours) return                                             // une génération déjà en cours n'est jamais relancée par un second clic
        jobDocument = viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… génération du document en cours", documents = it.documents.copy(progression = "Préparation…", avertissement = "", erreur = "", procedureVue = false)) }
            try {
                // Lot SAWALI 684 : l'historique est d'abord demandé au poste de la clinique (même fichier que Loois Windows), quand ce téléphone y est autorisé
                if (!sansFacture) {
                    val distant = if (reprise?.optString("genre") == "travail") null else historiqueDistant(d0, reprise)
                    if (distant != null) {
                        oublierPreparation()
                        maj { it.copy(documents = it.documents.copy(dernier = distant, avertissement = "", progression = ""), message = "Document téléchargé : ${distant.nom}") }
                        return@launch
                    }
                }
                val debut = java.time.LocalDate.parse(d0.debut); val fin = java.time.LocalDate.parse(d0.fin)
                val zone = codeZone(_etat.value.statut)
                val document: DocumentCaisse
                if (!sansFacture) {
                    val (pieces, manques) = lirePiecesPeriode(d0, debut, fin, reprise = reprise)
                    document = documentHistorique(pieces, d0.debut, d0.fin, d0.nature, zone, manques)
                } else {
                    val comptes = lireComptesPeriode(d0, debut, fin, reprise)
                    val jours = joursSansPiece(comptes, debut, fin, java.time.LocalDate.now(java.time.ZoneOffset.UTC))
                    val demandes = (java.time.temporal.ChronoUnit.DAYS.between(debut, minOf(fin, java.time.LocalDate.now(java.time.ZoneOffset.UTC))) + 1).toInt().coerceAtLeast(0)
                    document = documentJoursSansFacture(jours, d0.debut, d0.fin, zone, comptes.size.coerceAtMost(demandes), demandes)
                }
                majDocuments { it.copy(progression = "Fabrication du fichier ${if (d0.format == "pdf") "PDF" else "Excel"}…") }
                val extension = if (d0.format == "pdf") "pdf" else "xlsx"
                val nom = nomFichierDocument(if (sansFacture) "JoursSansFacture" else "Historique", zone, d0.debut, d0.fin, extension)
                val fichier = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) {
                    val octets = if (d0.format == "pdf") ExportPdf.construire(document, "Loois mobile · ${zone.ifBlank { "zone" }} · généré le ${jourFr(aujourdhui())}")
                                 else ExportXlsx.construire(document, if (sansFacture) "Jours sans facture" else "Historique")
                    FichiersTelechargement.enregistrer(getApplication(), nom, if (d0.format == "pdf") MIME_PDF else MIME_XLSX, octets).copy(lignes = document.lignes.size)
                }
                oublierPreparation()
                maj { it.copy(documents = it.documents.copy(dernier = fichier, avertissement = document.avertissement, procedureVue = true, progression = ""),
                    message = "Document téléchargé : ${fichier.nom} (${fichier.lignes} ligne(s))") }
            } catch (e: kotlinx.coroutines.CancellationException) { majDocuments { it.copy(progression = "") }; dire("Génération annulée : aucun fichier n'a été écrit.")
            } catch (e: Exception) {
                // Lot M17.2 : le motif reste affiché à l'écran (et pas seulement dans un message passager)
                majDocuments { it.copy(progression = "", erreur = (e.message ?: e.javaClass.simpleName)) }; gerer(e)
            } finally { maj { it.copy(enCours = false) } }
        }
    }

    /**
     * Lot SAWALI 684 — demande l'historique à un poste de la clinique par SAWALI, attend le fichier puis l'enregistre dans Téléchargements / Loois.
     * Rend null quand ce téléphone n'est pas concerné (aucun numéro autorisé rattaché, caissier, ou SAWALI injoignable) : le fichier est alors fabriqué sur le téléphone.
     */
    private suspend fun historiqueDistant(d0: DocumentsUi, reprise: JSONObject? = null): FichierGenere? {
        val corps = JSONObject().put("client", codeZone(_etat.value.statut).ifBlank { "X" }).put("debut", d0.debut).put("fin", d0.fin)
            .put("type", when (d0.nature) { "recus" -> 1; "factures" -> 2; else -> 0 }).put("format", if (d0.format == "pdf") "pdf" else "excel")
        val id = if (reprise != null) reprise.optString("id") else {
            val reponse = try { appelSawali { base -> api.appeler(base, "/api/android/historique", corps) } }
                          catch (e: ErreurReseau) { return null }
                          catch (e: ErreurApi) { if (e.code == 404) return null else throw e }          // serveur pas encore à jour
            if (!reponse.optBoolean("actif")) return null
            reponse.getString("id")
        }
        if (reprise == null) retenirPreparation("historique", id, d0, false)
        majDocuments { it.copy(progression = "Demande envoyée à la clinique… en attente d'un poste") }
        repeat(400) {                                                                                 // 20 minutes au plus
            kotlinx.coroutines.delay(3_000)
            val suivi = patienter { appelSawali { base -> api.appeler(base, "/api/android/historique/$id", methode = "GET") } }
            when (suivi.optString("etat")) {
                "prise" -> majDocuments { it.copy(progression = "La clinique prépare le fichier…") }
                "echec", "expiree" -> { oublierPreparation(); throw ErreurReseau(suivi.optString("erreur").ifBlank { "La clinique n'a pas pu produire le fichier." }) }
                "terminee" -> {
                    val complet = patienter { appelSawali { base -> api.appeler(base, "/api/android/historique/$id?fichier=true", methode = "GET", delaiLectureMs = 180_000) } }
                    val octets = android.util.Base64.decode(complet.getString("fichier"), android.util.Base64.DEFAULT)
                    return FichiersTelechargement.enregistrer(getApplication(), complet.getString("nom"), if (d0.format == "pdf") MIME_PDF else MIME_XLSX, octets)
                }
            }
        }
        throw ErreurReseau("La clinique n'a pas répondu à temps.")
    }

    /** Lot M19 — cherche les pièces de la période (méthode choisie) qui répondent au critère (n° de reçu, patient, dossier, preneur) ; le tableau de résultats montre les 50 premières. */
    fun rechercherRecus() {
        val d0 = _etat.value.documents
        val refus = refusPeriode(d0.debut, d0.fin, d0.maxHistorique)
        if (refus != null) { dire(refus); return }
        if (_etat.value.enCours) return
        jobDocument = viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… recherche des reçus en cours", documents = it.documents.copy(progression = "Préparation…", erreur = "", trouvees = emptyList(), recuImprime = null)) }
            try {
                val (pieces, manques) = lirePiecesPeriode(d0, java.time.LocalDate.parse(d0.debut), java.time.LocalDate.parse(d0.fin), avecCritere = true)
                val trouvees = filtrerPieces(pieces, d0.critere)
                majDocuments { it.copy(trouvees = trouvees, progression = "", avertissement = if (manques.isEmpty()) "" else "Lecture incomplète : ${manques.joinToString(" ; ")}.") }
                dire(if (trouvees.isEmpty()) "Aucun reçu ne répond à ce critère sur la période." else "${trouvees.size} reçu(s) trouvé(s) sur ${pieces.size} lu(s).")
            } catch (e: kotlinx.coroutines.CancellationException) { majDocuments { it.copy(progression = "") }; dire("Recherche annulée.")
            } catch (e: Exception) { majDocuments { it.copy(progression = "", erreur = (e.message ?: e.javaClass.simpleName)) }; gerer(e)
            } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Lot M19.1 — ouvre la recherche de reçu à réimprimer depuis le Registre des prestations : reprend la période et le patient déjà saisis dans ses critères. */
    fun ouvrirReimpressionDepuisRegistre() {
        val r = _etat.value.registre
        // Critères du registre repris tels quels : période, patient et n° de reçu (mots réunis : tous doivent se retrouver) ; la recherche part tout de suite et aboutit à la LISTE
        val critere = listOf(r?.patient.orEmpty(), r?.recu.orEmpty()).map { it.trim() }.filter { it.isNotEmpty() }.joinToString(" ")
        majDocuments { it.copy(debut = r?.debut?.takeIf { x -> x.length == 10 } ?: it.debut, fin = r?.fin?.takeIf { x -> x.length == 10 } ?: it.fin, nature = "tous", critere = critere,
            trouvees = emptyList(), selectionPiece = "", apercu = null, apercuPiece = null, recuImprime = null, erreur = "", avertissement = "") }
        maj { it.copy(ecran = Ecran.REIMPRESSION, retourReimpression = Ecran.REGISTRE) }
        rechercherRecus()
    }

    /**
     * Lot M19.3 — depuis l'Historique de caisse : la saisie (n° de pièce, patient ou dossier) ne s'ouvre PLUS directement sur le détail ; elle lance la recherche sur les 31 jours qui se terminent
     * au jour affiché (reçus ET factures d'hospitalisation) et montre d'abord la LISTE. La période se modifie ensuite sur l'écran de recherche.
     */
    fun ouvrirReimpressionDepuisHistorique() {
        val e = _etat.value
        val fin = e.jour.takeIf { it.length == 10 } ?: aujourdhui()
        majDocuments { it.copy(debut = decalerJour(fin, -30), fin = fin, nature = "tous", critere = e.recherche.trim(), trouvees = emptyList(), selectionPiece = "", apercu = null, apercuPiece = null, recuImprime = null, erreur = "", avertissement = "") }
        maj { it.copy(ecran = Ecran.REIMPRESSION, retourReimpression = Ecran.HISTORIQUE) }
        rechercherRecus()
    }

    /** Lot M19 — AFFICHE le reçu / la facture choisi(e) dans la liste (fenêtre), sans rien imprimer : l'impression se décide ensuite depuis la fenêtre. */
    fun afficherRecu(piece: PieceCaisse) {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… lecture du reçu ${piece.reference}") }
            try {
                val detail = lireDetail(appelSawali { base -> api.appeler(base, "/api/android/caisse/recu", JSONObject().put("reference", piece.reference)) })
                majDocuments { it.copy(apercu = detail, apercuPiece = piece, recuImprime = null, recuCache = "") }
                maj { it.copy(message = null) }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Lot M19.2 — un toucher sélectionne la ligne (un second toucher sur la même ligne la désélectionne) ; rien n'est lu ni imprimé. */
    fun selectionnerPiece(reference: String) = majDocuments { it.copy(selectionPiece = if (it.selectionPiece == reference) "" else reference, recuImprime = null, recuCache = "") }

    /** Lot M19.2 — imprime directement le détail de la pièce sélectionnée (PDF), sans passer par l'affichage. */
    fun imprimerPiece(piece: PieceCaisse) {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… impression du reçu ${piece.reference}") }
            try {
                val detail = lireDetail(appelSawali { base -> api.appeler(base, "/api/android/caisse/recu", JSONObject().put("reference", piece.reference)) })
                val zone = codeZone(_etat.value.statut)
                val nom = nomFichierRecu(piece.reference, piece.dateHeure)
                val octets = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { RecuPdf.construire(detail, piece.dossier, zone, jourFr(aujourdhui())) }
                val fichier = FichiersTelechargement.enregistrer(getApplication(), nom, MIME_PDF, octets).copy(lignes = detail.lignes.size)
                val cache = PartageRecu.copierDansCache(getApplication(), nom, octets)
                majDocuments { it.copy(recuImprime = fichier, recuCache = cache) }
                dire("Reçu ${piece.reference} imprimé (PDF) : partagez-le ou ouvrez-le.")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /**
     * Lot M22.1 — logo de la clinique du client (table AutresParamètresDOC de Biolog), lu chez le client par SAWALI. Gardé SUR LE TÉLÉPHONE par client (fichier + empreinte) : il n'est retéléchargé que
     * s'il a changé ; sans réseau, ou si la lecture échoue, on se sert de la copie gardée (null = reçu imprimé sans logo). Ne lève jamais d'exception.
     */
    private suspend fun lireLogo(): ByteArray? {
        val client = (_etat.value.statut?.client ?: "").replace(Regex("[^A-Za-z0-9_-]"), "_").ifBlank { "defaut" }
        val dossier = java.io.File(getApplication<Application>().filesDir, "logos").apply { mkdirs() }
        val image = java.io.File(dossier, "$client.img"); val empreinte = java.io.File(dossier, "$client.sha")
        val gardee = try { if (image.exists()) image.readBytes() else null } catch (e: Exception) { null }
        val shaGardee = try { if (gardee != null && empreinte.exists()) empreinte.readText() else "" } catch (e: Exception) { "" }
        return try {
            val j = appelSawali { base -> api.appeler(base, "/api/android/doc/logo", JSONObject().put("sha", shaGardee)) }
            if (!j.optBoolean("present")) gardee
            else if (j.isNull("logo")) gardee                                   // inchangé : la copie du téléphone est à jour
            else {
                val octets = android.util.Base64.decode(j.getString("logo"), android.util.Base64.DEFAULT)
                try { image.writeBytes(octets); empreinte.writeText(j.optString("sha")) } catch (e: Exception) { /* cache impossible : on imprime quand même */ }
                octets
            }
        } catch (e: Exception) { gardee }
    }

    /**
     * Lot M21 — imprime le reçu de caisse AU FORMAT BIOLOG (administrateur seulement : le serveur le refuse aussi). Lit le détail puis les données Biolog (en-tête de la clinique, patient, dossier,
     * mode de paiement, validité), fabrique le PDF A5 et le range comme les autres reçus (Téléchargements / Loois + copie partageable). Règles de Biolog : un reçu non payé ne s'imprime pas ;
     * reçus « R-… » comme factures d'hospitalisation.
     */
    fun imprimerBiolog(piece: PieceCaisse) {
        if (_etat.value.enCours) return
        if (_etat.value.droits?.administrateur != true) { dire("Le format Biolog est réservé à l'administrateur."); return }
        // M21.1 : une facture d'hospitalisation (n°/année) s'imprime avec la même mise en page que les reçus « R-… » (le serveur la lit déjà)
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… préparation du reçu au format Biolog") }
            try {
                val detail = lireDetail(appelSawali { base -> api.appeler(base, "/api/android/caisse/recu", JSONObject().put("reference", piece.reference)) })
                val donnees = lireDonneesBiolog(appelSawali { base -> api.appeler(base, "/api/android/caisse/recu/biolog", JSONObject().put("reference", piece.reference)) })
                // M21.3 : un reçu NON PAYÉ ne s'imprime que pour le compte de login « SUPERVISEU » (demande du propriétaire) ; les autres administrateurs sont refusés
                val avertir = donnees.regle == false
                if (avertir && _etat.value.utilisateur?.login?.trim()?.uppercase() != "SUPERVISEU") { dire("Ce reçu n'est pas payé : seul le compte SUPERVISEU peut l'imprimer au format Biolog."); return@launch }
                val logo = lireLogo()                                                // M22.1 : logo de la clinique (cache du téléphone si déjà lu)
                val nom = nomFichierRecuBiolog(piece.reference, piece.dateHeure)
                val octets = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { RecuBiologPdf.construire(detail, donnees, piece.dossier, java.time.LocalDateTime.now(), logo) }
                val fichier = FichiersTelechargement.enregistrer(getApplication(), nom, MIME_PDF, octets).copy(lignes = detail.lignes.size)
                val cache = PartageRecu.copierDansCache(getApplication(), nom, octets)
                majDocuments { it.copy(recuImprime = fichier, recuCache = cache) }
                dire("Reçu ${piece.reference} au format Biolog prêt : partagez-le ou ouvrez-le." + if (avertir) " Attention : ce reçu n'est pas marqué comme payé." else "")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun fermerApercuRecu() = majDocuments { it.copy(apercu = null, apercuPiece = null, recuImprime = null, recuCache = "") }

    /** Lot M19 — imprime le reçu affiché : PDF simple enregistré dans Téléchargements / Loois, avec une copie partageable (WhatsApp, e-mail…). */
    fun imprimerApercu() {
        val d = _etat.value.documents; val detail = d.apercu ?: return; val piece = d.apercuPiece ?: return
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… fabrication du PDF") }
            try {
                val zone = codeZone(_etat.value.statut)
                val nom = nomFichierRecu(piece.reference, piece.dateHeure)
                val octets = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { RecuPdf.construire(detail, piece.dossier, zone, jourFr(aujourdhui())) }
                val fichier = FichiersTelechargement.enregistrer(getApplication(), nom, MIME_PDF, octets).copy(lignes = detail.lignes.size)
                val cache = PartageRecu.copierDansCache(getApplication(), nom, octets)
                majDocuments { it.copy(recuImprime = fichier, recuCache = cache) }
                dire("Reçu ${piece.reference} imprimé (PDF) : partagez-le ou ouvrez-le.")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Lot M18 — travail préparé par SAWALI « quand terminé » : démarre, suit la progression (2,5 s), rend l'état final ; l'annulation est transmise à SAWALI. */
    private suspend fun travailSawali(d0: DocumentsUi, sansFacture: Boolean, avecCritere: Boolean = false, reprise: JSONObject? = null): Pair<String, JSONObject> {
                val travail = reprise?.optString("id") ?: appelSawali { base -> api.appeler(base, "/api/android/caisse/document/demarrer",
                    JSONObject().put("type", if (sansFacture) "sans_facture" else "historique").put("debut", d0.debut).put("fin", d0.fin).put("nature", d0.nature).put("caissier", _etat.value.caissierFiltre.trim()).put("critere", if (avecCritere) d0.critere.trim() else "")) }.getString("travail")
                // Une recherche de reçu (critère) ne se reprend pas : seuls les documents sont retenus
                if (reprise == null && !avecCritere) retenirPreparation("travail", travail, d0, sansFacture)
                var etat: JSONObject
                try {
                    while (true) {
                        kotlinx.coroutines.delay(2500)
                        // Lot M22.5 : une coupure (réseau, application en arrière-plan) ne fait plus abandonner : la préparation continue sur SAWALI
                        etat = patienter { appelSawali { base -> api.appeler(base, "/api/android/caisse/document/etat", JSONObject().put("travail", travail)) } }
                        val fait = etat.optInt("fait"); val total = etat.optInt("total")
                        when (etat.optString("etat")) {
                            "termine" -> break
                            "echec", "annule" -> { oublierPreparation(); throw IllegalStateException(etat.optString("erreur").ifBlank { "La préparation a échoué." }) }
                            else -> majDocuments { it.copy(progression = "SAWALI lit la période : $fait / $total jour(s)… ${etat.optInt("nombre")} pièce(s)") }
                        }
                    }
                } catch (c: kotlinx.coroutines.CancellationException) {
                    try { kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) { api.appeler(stockage.urlSawali, "/api/android/caisse/document/annuler", JSONObject().put("travail", travail)) } } catch (_: Exception) { }
                    throw c
                }
                return travail to etat
    }

    /** Pièces de la période selon la méthode choisie : « fin » = SAWALI prépare tout puis le téléphone récupère ; « page » = le téléphone lit tranche par tranche (7 jours) avec reprises. Rend (pièces, mentions de lecture incomplète). */
    private suspend fun lirePiecesPeriode(d0: DocumentsUi, debut: java.time.LocalDate, fin: java.time.LocalDate, avecCritere: Boolean = false, reprise: JSONObject? = null): Pair<List<PieceCaisse>, List<String>> {
        val pieces = mutableListOf<PieceCaisse>()
        if (d0.methode == "page") {
            val tranches = tranchesDePeriode(debut, fin, TRANCHE_PIECES); val coupes = mutableListOf<String>(); val echecs = mutableListOf<String>()
            val illisibles = mutableListOf<String>()      // lot M22.3 : valeurs trop grandes dans la base du client (comptées 0 par SAWALI, nommées)
            tranches.forEachIndexed { i, (a, b) ->
                majDocuments { it.copy(progression = "Page ${i + 1} / ${tranches.size} (du ${jourFr(a.toString())} au ${jourFr(b.toString())})… ${pieces.size} pièce(s)") }
                val lecture = lireAvecReprises("du ${jourFr(a.toString())} au ${jourFr(b.toString())}", echecs) {
                    // « illisibles » = ce téléphone sait afficher une valeur illisible : SAWALI peut alors lire le jour au lieu de le refuser en entier
                    val reponse = appelSawali { base -> api.appeler(base, "/api/android/caisse/pieces",
                        JSONObject().put("debut", a.toString()).put("fin", b.toString()).put("nature", d0.nature).put("caissier", _etat.value.caissierFiltre.trim()).put("illisibles", true)) }
                    illisibles += lireIllisibles(reponse)
                    lirePiecesTranche(reponse)
                }
                if (lecture != null) { pieces += lecture.first; coupes += lecture.second.map { "plus de 200 pièces le ${jourFr(it)} (non lues au-delà)" } }
            }
            if (echecs.size == tranches.size) throw IllegalStateException("Aucune période n'a pu être lue. Dernière erreur : ${echecs.last()}")
            return pieces to (coupes + mentionsDeLecture(echecs, illisibles))
        }
        val (travail, etat) = travailSawali(d0, false, avecCritere, reprise)
        val nonLus = etat.optJSONArray("jours_non_lus")?.let { x -> (0 until x.length()).map { x.getString(it) } } ?: emptyList()
        val heures = etat.optJSONArray("heures_coupees")?.let { x -> (0 until x.length()).map { x.getString(it) } } ?: emptyList()
        for (page in 0 until etat.optInt("pages")) {
            majDocuments { it.copy(progression = "Téléchargement du résultat… page ${page + 1} / ${etat.optInt("pages")}") }
            pieces += lirePiecesTranche(patienter { appelSawali { base -> api.appeler(base, "/api/android/caisse/document/page", JSONObject().put("travail", travail).put("page", page)) } }).first
        }
        return pieces to (mentionsDeLecture(nonLus, lireIllisibles(etat)) + (if (heures.isEmpty()) emptyList() else listOf("plus de 200 pièces dans une même heure : ${heures.joinToString(", ")}")))
    }

    /** Comptes par jour de la période (jours sans facture), selon la méthode choisie ; un jour non lu = arrêt (il fausserait le résultat). */
    private suspend fun lireComptesPeriode(d0: DocumentsUi, debut: java.time.LocalDate, fin: java.time.LocalDate, reprise: JSONObject? = null): Map<java.time.LocalDate, Int> {
        if (d0.methode == "page") {
            val tranches = tranchesDePeriode(debut, fin, TRANCHE_COMPTES)
            val comptes = mutableMapOf<java.time.LocalDate, Int>(); val echecs = mutableListOf<String>()
            tranches.forEachIndexed { i, (a, b) ->
                majDocuments { it.copy(progression = "Page ${i + 1} / ${tranches.size} (du ${jourFr(a.toString())} au ${jourFr(b.toString())})…") }
                val lu = lireAvecReprises("du ${jourFr(a.toString())} au ${jourFr(b.toString())}", echecs) {
                    lireComptesJours(appelSawali { base -> api.appeler(base, "/api/android/caisse/comptes-jours", JSONObject().put("debut", a.toString()).put("fin", b.toString())) })
                }
                if (lu != null) comptes += lu
            }
            if (echecs.isNotEmpty()) throw IllegalStateException("Lecture incomplète, document non généré (une période manquante fausserait les jours sans facture). Périodes en échec : ${echecs.joinToString(" ; ")}")
            return comptes
        }
        val (_, etat) = travailSawali(d0, true, reprise = reprise)
        return lireComptesJours(JSONObject().put("jours", etat.optJSONArray("comptes") ?: org.json.JSONArray()))
    }

    /** Lot M17.2 — lit une tranche avec 3 essais (pause de 2 s puis 5 s). Annulation : propagée. Échec définitif : noté dans [echecs] et rend null, la génération continue. */
    private suspend fun <T> lireAvecReprises(libelle: String, echecs: MutableList<String>, lecture: suspend () -> T): T? {
        var derniere: Exception? = null
        for (essai in 1..3) {
            try { return lecture() }
            catch (c: kotlinx.coroutines.CancellationException) { throw c }
            catch (e: ErreurApi) { if (e.code == 401 || e.code == 403) throw e; derniere = e }      // session expirée / interdit : inutile de réessayer
            catch (e: Exception) { derniere = e }
            if (essai < 3) kotlinx.coroutines.delay(if (essai == 1) 2000L else 5000L)
        }
        echecs += "$libelle (${derniere?.message ?: "erreur"})"
        return null
    }

    private var jobDocument: kotlinx.coroutines.Job? = null
    /** Annule la génération en cours (lecture par tranches) : le fichier n'est écrit qu'à la fin, donc rien de partiel n'est laissé dans Téléchargements. */
    fun annulerDocument() { oublierPreparation(); jobDocument?.cancel() }

    /** Lot M22.5 — préparation lancée et pas encore récupérée, pour la zone affichée et de moins de 24 h (SAWALI l'efface ensuite) ; null = aucune. */
    fun preparationEnAttente(): JSONObject? {
        val brut = stockage.preparationEnAttente
        if (brut.isBlank()) return null
        val p = try { JSONObject(brut) } catch (_: org.json.JSONException) { return null }
        return if (preparationReprenable(p, codeZone(_etat.value.statut), System.currentTimeMillis())) p else null
    }

    fun reprendreDocument() {
        val p = preparationEnAttente() ?: return
        genererDocument(p.optBoolean("sans_facture"), p)
    }

    /** « Abandonner » : la préparation est oubliée par le téléphone (elle s'efface seule de SAWALI au bout de 24 h). */
    fun abandonnerPreparation() { oublierPreparation(); dire("Préparation abandonnée.") }

    private fun oublierPreparation() { stockage.preparationEnAttente = "" }

    private fun retenirPreparation(genre: String, id: String, d0: DocumentsUi, sansFacture: Boolean) {
        stockage.preparationEnAttente = JSONObject().put("genre", genre).put("id", id).put("debut", d0.debut).put("fin", d0.fin).put("nature", d0.nature)
            .put("format", d0.format).put("sans_facture", sansFacture).put("zone", codeZone(_etat.value.statut)).put("cree", System.currentTimeMillis()).toString()
    }

    /** Appel de suivi qui survit aux coupures : environ 30 minutes d'essais (toutes les 3 s) ; un refus du serveur (session, droits, introuvable) remonte tout de suite. */
    private suspend fun <T> patienter(appelSuivi: suspend () -> T): T {
        var echecs = 0
        while (true) {
            try { return appelSuivi() }
            catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) {
                if (e is ErreurApi && !erreurPassagere(e.code)) { if (e.code == 404) oublierPreparation(); throw e }
                if (++echecs >= 600) throw e
                majDocuments { it.copy(progression = "Connexion coupée : la préparation continue, reprise automatique…") }
                kotlinx.coroutines.delay(3_000)
            }
        }
    }

    /** Lot M17.1 — durées maximales réglées dans Paramètres → Documents de caisse (de 7 à 366 jours) ; préférence de l'appareil, sans effet sur le serveur. */
    fun enregistrerLimitesDocuments(historique: Int, sansFacture: Int) {
        val h = historique.coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE); val s = sansFacture.coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE)
        stockage.joursMaxHistorique = h; stockage.joursMaxSansFacture = s
        majDocuments { it.copy(maxHistorique = h, maxSansFacture = s) }
        dire("Enregistré : historique $h jours au plus, jours sans facture $s jours au plus.")
    }

    /** Lot M9 : ouvre le pointage d'inventaire depuis n'importe quel écran (aucune connexion Loois nécessaire) et retient où revenir. */
    fun allerPointage() = maj { it.copy(retourPointage = it.ecran, ecran = Ecran.POINTAGE) }
    fun retour() = maj {
        it.copy(ecran = when (it.ecran) { Ecran.DETAIL -> it.retourDetail; Ecran.POINTAGE -> it.retourPointage; Ecran.HISTORIQUE, Ecran.CORRECTIONS, Ecran.TABLEAU, Ecran.RAPIDE, Ecran.PARAMETRES, Ecran.MEDECINS, Ecran.TIERS, Ecran.REGISTRE, Ecran.JOURNAL_SQL, Ecran.DOCUMENTS -> if (it.utilisateur != null) Ecran.MENU else Ecran.CONNEXION; Ecran.REIMPRESSION -> it.retourReimpression; else -> it.ecran })
    }
    fun changerJour(jour: String) = maj { it.copy(jour = jour) }
    fun changerCaissier(c: String) = maj { it.copy(caissierFiltre = c) }
    // ------------------------------------------------------------------------------------------------------------ lot M6 : le superviseur modifie « Réglé » et « Visé »
    /** Un toucher sur « Réglé » / « Visé » change la valeur À L'ÉCRAN ; rien n'est écrit tant que le superviseur n'a pas confirmé. Revenir à la valeur d'origine annule le changement. */
    fun basculerRegle() = maj { e -> val d = e.detail ?: return@maj e; val actuel = e.editRegle ?: d.infos.regle ?: false; val nouveau = !actuel
        e.copy(editRegle = if (nouveau == d.infos.regle) null else nouveau) }
    fun basculerVise() = maj { e -> val d = e.detail ?: return@maj e; val actuel = e.editVise ?: d.infos.vise ?: false; val nouveau = !actuel
        e.copy(editVise = if (nouveau == d.infos.vise) null else nouveau) }
    fun annulerModifs() = maj { it.copy(editRegle = null, editVise = null, editDate = null, editPartAssure = null, editPartAssureur = null, confirmerModif = false) }
    /** Lot M8 — nouvelle date de vente : JAMAIS après la date du jour (le serveur le contrôle aussi) ; remettre la date d'origine annule le changement. */
    fun changerDateVente(jour: String) = maj { e ->
        val d = e.detail ?: return@maj e
        if (jour > aujourdhui()) e.copy(message = "La date de vente ne peut pas dépasser la date du jour (${jourFr(aujourdhui())}).")
        else e.copy(editDate = if (jour == d.recu.dateVente) null else jour)
    }

    /** Lots M7 à M8.1 — la personne tape CHAQUE part elle-même : AUCUN recalcul automatique de la contrepartie (décision du propriétaire, 27/11/2026 : « ne jamais recalculer les parts pour le moment »).
     *  Revenir aux deux parts d'origine annule le changement ; l'enregistrement exige que part assuré + part assureur fassent le montant total. */
    fun changerPartAssure(t: String) = maj { e -> partsModifiees(e, t, true) }
    fun changerPartAssureur(t: String) = maj { e -> partsModifiees(e, t, false) }
    private fun partsModifiees(e: UiEtat, texte: String, assure: Boolean): UiEtat {
        val d = e.detail ?: return e
        val pa = if (assure) texte else (e.editPartAssure ?: formaterNombreSaisi(d.recu.partAssure))
        val pr = if (assure) (e.editPartAssureur ?: formaterNombreSaisi(d.recu.partAssureur)) else texte
        val origine = Math.abs((lireNombreSaisi(pa) ?: -1.0) - d.recu.partAssure) < 0.005 && Math.abs((lireNombreSaisi(pr) ?: -1.0) - d.recu.partAssureur) < 0.005
        return if (origine) e.copy(editPartAssure = null, editPartAssureur = null) else e.copy(editPartAssure = pa, editPartAssureur = pr)
    }
    fun demanderConfirmationModif() = maj {
        val parts = it.editPartAssure != null
        val total = it.detail?.infos?.montantTotal
        val a = lireNombreSaisi(it.editPartAssure); val r = lireNombreSaisi(it.editPartAssureur)
        val valides = !parts || (a != null && r != null)
        val somme = !parts || (total != null && a != null && r != null && Math.abs(a + r - total) <= 0.01)
        if (!valides) it.copy(message = "Part invalide : tapez un nombre pour la part assuré ET pour la part assureur.")
        else if (!somme) it.copy(message = "Part assuré + part assureur doivent faire le montant total (${formaterMontant(total ?: 0.0)}).")
        else if (it.editRegle != null || it.editVise != null || it.editDate != null || parts) it.copy(confirmerModif = true) else it
    }
    fun fermerConfirmationModif() = maj { it.copy(confirmerModif = false) }

    /** Écrit les changements dans la base HFSQL du client (via SAWALI), puis relit : on n'affiche « enregistré » que si le serveur l'a confirmé. */
    fun enregistrerModifs() {
        val d = _etat.value.detail ?: return
        val regle = _etat.value.editRegle; val vise = _etat.value.editVise
        val partA = _etat.value.editPartAssure?.let { lireNombreSaisi(it) }; val partR = _etat.value.editPartAssureur?.let { lireNombreSaisi(it) }
        val date = _etat.value.editDate
        if (_etat.value.enCours || (regle == null && vise == null && partA == null && date == null)) return
        viewModelScope.launch {
            maj { it.copy(confirmerModif = false, enCours = true, message = "Patientez… enregistrement dans la base du client en cours") }
            try {
                val corps = JSONObject().put("reference", d.recu.reference)
                if (regle != null) corps.put("regle", regle)
                if (vise != null) corps.put("vise", vise)
                if (date != null) corps.put("date_vente", date)
                if (partA != null && partR != null) { corps.put("part_assure", partA); corps.put("part_assureur", partR) }      // les deux parts : le serveur vérifie qu'elles font le total
                val r = appel { base -> api.appeler(base, "/api/android/caisse/recu/modifier", corps) }
                val infos = lireInfos(r.optJSONObject("infos"))
                val recuRelu = r.optJSONObject("recu")?.let { lireRecu(it) }
                maj { it.copy(detail = it.detail?.copy(infos = infos, recu = recuRelu ?: it.detail.recu), editRegle = null, editVise = null, editDate = null, editPartAssure = null, editPartAssureur = null, message = "✔ Enregistré dans la base du client : réglé ${if (infos.regle == true) "oui" else "non"}, visé ${if (infos.vise == true) "oui" else "non"}${if (date != null) " ; date ${jourFr(recuRelu?.dateVente ?: date)}" else ""}${if (partA != null) " ; parts ${formaterMontant(recuRelu?.partAssure ?: 0.0)} / ${formaterMontant(recuRelu?.partAssureur ?: 0.0)}" else ""}.") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun changerRecherche(t: String) = maj { it.copy(recherche = t, resultatsRecherche = null) }

    /** Lot M5 — retrouve un reçu par son numéro (complet ou fin du numéro). Un seul reçu : il s'ouvre ; plusieurs : liste à choisir ; aucun : message clair. */
    fun rechercherRecu() {
        val saisie = _etat.value.recherche.trim()
        if (_etat.value.enCours) return                                     // jamais deux lectures en même temps
        if (saisie.length < 3) { maj { it.copy(message = "Tapez le numéro du reçu (au moins 3 chiffres, ex. R-202630889) ou d'une facture d'hospitalisation (ex. 0461/2026).") }; return }
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… recherche du reçu $saisie en cours") }
            try {
                val r = lireRecherche(appel { base -> api.appeler(base, "/api/android/caisse/recu/recherche", JSONObject().put("numero", saisie)) })
                when (r.recus.size) {
                    0 -> maj { it.copy(resultatsRecherche = emptyList(), message = "Aucun reçu ne porte le numéro ${r.numero}${if (_etat.value.droits?.voirTousLesRecus == true) "" else " parmi les vôtres"}.") }
                    1 -> { maj { it.copy(resultatsRecherche = null, message = null) }; ouvrirRecu(r.recus[0].reference, Ecran.HISTORIQUE) }
                    else -> maj { it.copy(resultatsRecherche = r.recus, message = "${r.recus.size} reçus correspondent : choisissez-en un.") }
                }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }
    fun basculerTriColonne(c: ColonneTri) = maj { it.copy(tri = basculerTri(it.tri, c)) }
    fun filtrerACorriger(v: Boolean) = maj { it.copy(seulementACorriger = v, message = it.corrections?.let { c -> messageCorrections(c, v) } ?: it.message) }

    /** Lot M13.2 : le message dit ce qui est AFFICHÉ selon le choix « Reçus à corriger seulement » (avant : toujours « N à corriger sur M », même quand tous les reçus sont affichés). */
    private fun messageCorrections(r: ListeRecus, seulementACorriger: Boolean): String =
        if (seulementACorriger) "${r.nombreACorriger} reçu(s) à corriger sur ${r.recus.size} reçu(s) du jour"
        else "${r.recus.size} reçu(s) du jour affichés, dont ${r.nombreACorriger} à corriger — ${formaterMontant(r.total)}"

    // ------------------------------------------------------------------------------------------------------------ Historique de Caisse, détail, corrections
    private fun corpsJour(): JSONObject = JSONObject().put("date", _etat.value.jour).put("caissier", _etat.value.caissierFiltre.trim())

    fun chargerHistorique() {
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… lecture de l'historique de caisse en cours") }
            try {
                val r = lireListeRecus(appel { base -> api.appeler(base, "/api/android/caisse/historique", corpsJour()) })
                maj { it.copy(historique = r, tri = Tri(), message = "${r.recus.size} reçu(s) — ${formaterMontant(r.total)}${if (r.tronque) " (liste limitée à 200 : filtrez par caissier)" else ""}") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun ouvrirRecu(reference: String, depuis: Ecran) {
        viewModelScope.launch {
            maj { it.copy(enCours = true, selection = reference, message = "Patientez… lecture du reçu $reference") }
            try {
                val d = lireDetail(appel { base -> api.appeler(base, "/api/android/caisse/recu", JSONObject().put("reference", reference)) })
                maj { it.copy(detail = d, ecran = Ecran.DETAIL, retourDetail = depuis, message = null, editRegle = null, editVise = null, confirmerModif = false) }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun chargerCorrections() {
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… recherche des reçus à corriger en cours") }
            try {
                val r = lireListeRecus(appel { base -> api.appeler(base, "/api/android/corrections/liste", corpsJour()) })
                maj { it.copy(corrections = r, message = messageCorrections(r, it.seulementACorriger)) }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    /** Tableau de bord : le JOUR s'affiche d'abord (une requête), puis les 7 derniers jours se chargent à part (7 comptages) sans bloquer l'écran. */
    fun chargerTableau() {
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… lecture du tableau de bord en cours") }
            try {
                val t = lireTableau(appel { base -> api.appeler(base, "/api/android/tableau-de-bord", corpsJour()) })
                maj { it.copy(tableau = t, enCours = false, message = "${t.nombre} reçu(s) — ${formaterMontant(t.total)}") }
            } catch (e: Exception) { maj { it.copy(enCours = false) }; gerer(e); return@launch }
            maj { it.copy(semaineEnCours = true) }
            try {
                val w = lireSemaine(appel { base -> api.appeler(base, "/api/android/tableau-de-bord/semaine", JSONObject().put("date", _etat.value.jour)) })
                maj { it.copy(semaine = w) }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(semaineEnCours = false) } }
        }
    }

    // ------------------------------------------------------------------------------------------------------------ lot M14 : comptes des médecins (SAWALI lot 510)
    // Lecture ET écriture passent par SAWALI (Internet) : la passerelle locale est en lecture seule et ne connaît pas ces fonctions. Rien n'est affiché « enregistré » avant la relecture faite par le serveur.
    fun chargerMedecins() {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… lecture des médecins en cours") }
            try {
                val r = lireListeMedecins(appelSawali { b -> api.appeler(b, "/api/android/medecins/liste", JSONObject().put("recherche", "").put("actifs_seulement", false)) })
                maj { it.copy(medecins = r, message = "${r.total} médecin(s)${if (r.tronque) " (liste limitée : affinez la recherche)" else ""}") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }
    fun changerRechercheMedecin(t: String) = maj { it.copy(rechercheMedecin = t) }
    fun filtrerMedecinsActifs(v: Boolean) = maj { it.copy(medecinsActifsSeulement = v) }
    fun ouvrirFicheMedecin(m: Medecin?) = maj { it.copy(ficheMedecin = m ?: Medecin()) }
    fun fermerFicheMedecin() = maj { it.copy(ficheMedecin = null) }

    /** Remplace (ou ajoute) un médecin dans la liste affichée, sans relire toute la liste. */
    private fun medecinMisAJour(m: Medecin) = maj {
        val l = it.medecins; val vue = l?.medecins ?: emptyList()
        val nouvelle = if (vue.any { x -> x.id == m.id }) vue.map { x -> if (x.id == m.id) m else x } else vue + m
        it.copy(medecins = (l ?: ListeMedecins(emptyList(), 0, false, emptyList())).copy(medecins = nouvelle, total = nouvelle.size,
            domaines = ((l?.domaines ?: emptyList()) + (if (m.domaine.isBlank()) emptyList() else listOf(Specialite(m.domaine, m.domaineLibelle)))).distinctBy { d -> d.code }.sortedBy { d -> d.libelle.lowercase() }))
    }

    fun enregistrerMedecin(m: Medecin) {
        val erreur = erreurMedecin(m)
        if (erreur != null) { dire(erreur); return }
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… enregistrement du médecin en cours") }
            try {
                val r = appelSawali { b -> api.appeler(b, "/api/android/medecins/enregistrer", medecinVersJson(m.copy(nom = m.nom.trim(), prenoms = m.prenoms.trim()))) }
                val relu = lireMedecin(r.getJSONObject("medecin"))
                medecinMisAJour(relu)
                maj { it.copy(ficheMedecin = null, message = if (r.optBoolean("ajoute")) "✔ Médecin ajouté (code ${relu.id}) : ${relu.titre} ${relu.nom} ${relu.prenoms}".replace("  ", " ") else "✔ Médecin ${relu.nom} enregistré.") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun activiteMedecin(m: Medecin, actif: Boolean) {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… ${if (actif) "réactivation" else "inactivation"} en cours") }
            try {
                val relu = lireMedecin(appelSawali { b -> api.appeler(b, "/api/android/medecins/activite", JSONObject().put("id", m.id).put("en_activite", actif)) }.getJSONObject("medecin"))
                medecinMisAJour(relu)
                maj { it.copy(ficheMedecin = null, message = "✔ ${relu.nom} est maintenant ${if (relu.enActivite) "en activité" else "inactif"}.") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    fun supprimerMedecin(m: Medecin) {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… suppression en cours") }
            try {
                appelSawali { b -> api.appeler(b, "/api/android/medecins/supprimer", JSONObject().put("id", m.id)) }
                maj { it.copy(ficheMedecin = null, medecins = it.medecins?.let { l -> l.copy(medecins = l.medecins.filter { x -> x.id != m.id }, total = l.total - 1) }, message = "✔ Médecin ${m.nom} supprimé.") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    // ------------------------------------------------------------------------------------------------------------ lot M15 : tiers = Assurance et PreneurC (SAWALI lot 513)
    // Comme les médecins : lecture ET écriture passent par SAWALI ; rien n'est affiché « enregistré » avant la relecture faite par le serveur.
    /**
     * Lit la liste PAR PAGES de 200 (limite du client SQL à distance). `suite` = vrai : lit la page suivante et l'AJOUTE à celle déjà lue. `recherche` non vide : SAWALI cherche dans TOUTE la table (pas seulement les pages lues)
     * et la liste affichée est remplacée par le résultat. Sinon : première page.
     */
    fun chargerTiers(type: String, recherche: String = "", suite: Boolean = false) {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            val actuelle = _etat.value.tiers[type]
            val decalage = if (suite && actuelle != null) actuelle.suivant else 0
            maj { it.copy(enCours = true, message = if (suite) "Patientez… lecture des fiches suivantes en cours" else "Patientez… lecture de la liste en cours") }
            try {
                val r = lireListeTiers(appelSawali { b -> api.appeler(b, "/api/android/tiers/liste", JSONObject().put("type", type).put("recherche", recherche).put("decalage", decalage)) })
                val fusion = if (suite && actuelle != null) {
                    val deja = actuelle.fiches.map { f -> f.id }.toSet()
                    actuelle.copy(fiches = actuelle.fiches + r.fiches.filter { f -> f.id !in deja }, aSuite = r.aSuite, suivant = r.suivant)
                } else r.copy(                                                      // première page : les listes annexes (assurances, formes, souscripteurs) viennent avec elle ; une recherche garde celles déjà lues
                    assurances = if (r.assurances.isEmpty()) actuelle?.assurances ?: emptyList() else r.assurances, formes = if (r.formes.isEmpty()) actuelle?.formes ?: emptyList() else r.formes,
                    souscripteurs = if (r.souscripteurs.isEmpty()) actuelle?.souscripteurs ?: emptyList() else r.souscripteurs)
                maj { it.copy(tiers = it.tiers + (type to fusion), message = "${fusion.fiches.size} fiche(s) lue(s)${if (fusion.aSuite) " : d'autres suivent (Charger la suite)" else ""}") }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }
    /** Change d'onglet (la recherche repart de zéro) et lit la liste si elle n'a pas encore été lue. */
    fun choisirTypeTiers(type: String) {
        maj { it.copy(typeTiers = type, rechercheTiers = "") }
        if (_etat.value.tiers[type] == null) chargerTiers(type)
    }
    fun changerRechercheTiers(t: String) = maj { it.copy(rechercheTiers = t) }
    /** Ouvre une fiche existante, ou une NOUVELLE (null) : code vide (attribué par SAWALI à l'enregistrement). */
    fun ouvrirFicheTiers(t: Tiers?) = maj { it.copy(ficheTiers = t ?: Tiers(typePpc = if (it.typeTiers == TYPE_PRENEUR) "BON" else ""), ficheTiersNouveau = t == null) }
    fun fermerFicheTiers() = maj { it.copy(ficheTiers = null, ficheTiersNouveau = false) }

    fun enregistrerTiers(t: Tiers) {
        val type = _etat.value.typeTiers; val nouveau = _etat.value.ficheTiersNouveau
        val propre = t.copy(id = t.id.trim(), nom = t.nom.trim())
        val erreur = erreurTiers(type, propre)
        if (erreur != null) { dire(erreur); return }
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… enregistrement en cours") }
            try {
                val r = appelSawali { b -> api.appeler(b, "/api/android/tiers/enregistrer", tiersVersJson(type, propre, nouveau)) }
                val relu = lireTiers(r.getJSONObject("fiche"))
                maj {
                    val l = it.tiers[type]; val vue = l?.fiches ?: emptyList()
                    val nouvelle = if (vue.any { x -> x.id == relu.id }) vue.map { x -> if (x.id == relu.id) relu else x } else vue + relu
                    val maj = (l ?: ListeTiers(type, emptyList(), false, 0, "", emptyList(), emptyList(), emptyList())).copy(fiches = nouvelle)
                    // Un preneur rattaché (ou détaché) change la « Liste des Souscripteurs Affiliés » de l'assurance : mise à jour sur place
                    val assur = it.tiers[TYPE_ASSURANCE]
                    val tiers2 = if (type == TYPE_PRENEUR && assur != null) it.tiers + (TYPE_ASSURANCE to assur.copy(souscripteurs = assur.souscripteurs.filter { x -> x.id != relu.id } +
                        (if (relu.codeAssurance.isBlank()) emptyList() else listOf(Souscripteur(relu.id, relu.nom, relu.telephone, relu.plafond, relu.ppc, relu.codeAssurance))))) else it.tiers
                    it.copy(tiers = tiers2 + (type to maj), ficheTiers = null, ficheTiersNouveau = false,
                        message = if (r.optBoolean("ajoute")) "✔ Fiche ajoutée (code ${relu.id}) : ${relu.nom}" else "✔ ${relu.nom} enregistré.")
                }
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }


    // ------------------------------------------------------------------------------------------------------------ lot M16 : Registre des prestations (SAWALI lot 514)
    private fun majRegistre(f: (RegistreUi) -> RegistreUi) = maj { it.copy(registre = f(it.registre ?: RegistreUi())) }
    fun ouvrirRegistre() {
        maj { it.copy(ecran = Ecran.REGISTRE, registre = it.registre ?: RegistreUi()) }
        if (_etat.value.registre?.medecins.isNullOrEmpty()) chargerListesRegistre()       // listes de filtre remplies DÈS L'OUVERTURE, avant toute recherche
    }

    /** Lit seulement les listes des filtres (médecins, catégories, souscripteurs), sans lire de reçus ; silencieux en cas d'échec (la 1re recherche les rapportera). */
    fun chargerListesRegistre() {
        viewModelScope.launch {
            try {
                val r0 = _etat.value.registre ?: RegistreUi()
                val corps = JSONObject().put("debut", r0.debut.trim()).put("fin", r0.fin.trim()).put("listes", true)
                val p = lirePageRegistre(appelSawali { b -> api.appeler(b, "/api/android/registre/lire", corps) })
                majRegistre { r -> r.copy(medecins = p.medecins, domaines = p.domaines, souscripteurs = p.souscripteurs) }
            } catch (e: Exception) { /* pas de message : les listes viendront avec la première recherche */ }
        }
    }

    // ------------------------------------------------------------------------------------------------------------ lot M16.1 : journal des requêtes SQL (super-administrateur)
    fun ouvrirJournalSql() { maj { it.copy(ecran = Ecran.JOURNAL_SQL) }; chargerJournalSql() }
    /** Relit les 100 dernières requêtes SQL du client (toutes sources) ; toast « … en cours » puis résultat (règle 17). */
    fun chargerJournalSql() {
        if (_etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… lecture du journal des requêtes SQL en cours") }
            try {
                val l = lireJournalSql(appelSawali { b -> api.appeler(b, "/api/android/sql/journal", JSONObject().put("limite", 100)) })
                maj { it.copy(journalSql = l) }
                dire("${l.size} requête(s) lue(s)")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }
    /** Filtres du registre : période, patient, n° de reçu (envoyés à HFSQL), médecin et catégorie (appliqués par SAWALI). Rien n'est lu avant « Filtrer ». */
    fun filtresRegistre(debut: String? = null, fin: String? = null, patient: String? = null, recu: String? = null, medecin: String? = null, domaine: String? = null, client: String? = null) =
        majRegistre { r -> r.copy(client = client ?: r.client, debut = debut ?: r.debut, fin = fin ?: r.fin, patient = patient ?: r.patient, recu = recu ?: r.recu, medecin = medecin ?: r.medecin, domaine = domaine ?: r.domaine) }
    fun basculerLigneRegistre(cle: String) = majRegistre { r -> r.copy(selection = if (cle in r.selection) r.selection - cle else r.selection + cle) }
    /** Déplie ou replie le bloc des critères. */
    fun basculerCriteresRegistre() = majRegistre { it.copy(criteresOuverts = !it.criteresOuverts) }
    fun fermerCorrectionRegistre() = majRegistre { it.copy(correction = false) }
    fun ouvrirCorrectionRegistre() = majRegistre { it.copy(correction = it.selection.isNotEmpty()) }

    /** Lit UNE page de 200 reçus (première page ou suite : les lignes lues s'AJOUTENT) ; toast « … en cours » puis résultat (règle 17). */
    fun chargerRegistre(suite: Boolean = false) {
        if (_etat.value.enCours) return
        val r0 = _etat.value.registre ?: RegistreUi()
        val erreur = erreurPeriodeRegistre(r0.debut, r0.fin)
        if (erreur != null) { dire(erreur); return }
        viewModelScope.launch {
            val decalage = if (suite) r0.suivant else 0
            maj { it.copy(enCours = true, message = if (suite) "Patientez… lecture de la suite du registre en cours" else "Patientez… lecture du registre en cours") }
            try {
                val corps = JSONObject().put("debut", r0.debut.trim()).put("fin", r0.fin.trim()).put("decalage", decalage).put("patient", r0.patient.trim()).put("recu", r0.recu.trim())
                    .put("medecin", r0.medecin).put("domaine", r0.domaine).put("client", r0.client)
                val p = lirePageRegistre(appelSawali { b -> api.appeler(b, "/api/android/registre/lire", corps) })
                majRegistre { r ->
                    val lignes = if (suite) r.lignes + p.lignes.filter { n -> r.lignes.none { x -> x.cle == n.cle } } else p.lignes
                    r.copy(lignes = lignes, suivant = p.suivant, aSuite = p.aSuite, lu = true, selection = if (suite) r.selection else emptySet(), criteresOuverts = if (suite) r.criteresOuverts else false,
                        souscripteurs = if (p.souscripteurs.isNotEmpty()) p.souscripteurs else r.souscripteurs,
                        medecins = if (p.medecins.isNotEmpty()) p.medecins else r.medecins, domaines = if (p.domaines.isNotEmpty()) p.domaines else r.domaines)
                }
                dire("${_etat.value.registre?.lignes?.size ?: 0} ligne(s) lue(s)${if (p.aSuite) " : d'autres reçus suivent (Charger la suite)" else ""}")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
            if (!suite) chercherPiecesRegistre()        // lot M20 : la loupe alimente AUSSI la liste des reçus et factures d'hospitalisation
        }
    }

    /**
     * Lot M20 — liste des PIÈCES (reçus et factures d'hospitalisation) répondant aux critères du registre (période, patient, n° de reçu) : une ligne par pièce, SANS détail tant qu'on ne l'ouvre pas.
     * Les filtres médecin, catégorie et souscripteur ne concernent que les lignes de prestations. Sans patient ni n° de reçu, la liste n'est pas lue (trop de pièces) : on le dit.
     */
    fun chercherPiecesRegistre() {
        val r = _etat.value.registre ?: return
        val critere = listOf(r.patient, r.recu).map { it.trim() }.filter { it.isNotEmpty() }.joinToString(" ")
        majDocuments { it.copy(debut = r.debut.trim(), fin = r.fin.trim(), nature = "tous", critere = critere, trouvees = emptyList(), selectionPiece = "", apercu = null, apercuPiece = null, recuImprime = null, erreur = "", avertissement = "") }
        if (critere.isEmpty()) return
        rechercherRecus()
    }

    /**
     * Lot M20.1 — « Réinitialiser » : remet TOUTE la fenêtre du Registre à zéro (période du jour, patient, n° de reçu, médecin, catégorie, souscripteur, lignes lues, sélection, vue, liste des pièces,
     * fenêtre de détail, recherche en cours annulée). Les listes de choix déjà lues (médecins, catégories, souscripteurs) sont gardées : inutile de les relire.
     */
    fun reinitialiserRegistre() {
        jobDocument?.cancel()
        val r = _etat.value.registre
        majRegistre { RegistreUi(medecins = r?.medecins.orEmpty(), domaines = r?.domaines.orEmpty(), souscripteurs = r?.souscripteurs.orEmpty()) }
        majDocuments { it.copy(trouvees = emptyList(), selectionPiece = "", critere = "", apercu = null, apercuPiece = null, recuImprime = null, recuCache = "", progression = "", erreur = "", avertissement = "") }
        maj { it.copy(enCours = false, message = "Registre réinitialisé : critères, résultats et sélection remis à zéro.") }
    }

    fun basculerVueRegistre(vue: String) = majRegistre { it.copy(vue = vue) }

    /** Corrige le prestataire des lignes SÉLECTIONNÉES (code vide = aucun prestataire) ; SAWALI écrit, relit et répond ligne par ligne ; les lignes confirmées sont mises à jour sur place. */
    fun corrigerRegistre(codeMedecin: String) {
        val r = _etat.value.registre ?: return
        val choisies = r.lignes.filter { it.cle in r.selection }
        if (choisies.isEmpty() || _etat.value.enCours) return
        viewModelScope.launch {
            maj { it.copy(enCours = true, message = "Patientez… correction des prestataires en cours") }
            try {
                val tableau = org.json.JSONArray()
                choisies.forEach { l -> tableau.put(JSONObject().put("reference", l.reference).put("code_produit", l.codeProduit).put("code_prestataire", l.codePrestataire).put("identite_prestataire", l.identitePrestataire)) }
                val rep = appelSawali { b -> api.appeler(b, "/api/android/registre/corriger", JSONObject().put("lignes", tableau).put("code_medecin", codeMedecin)) }
                val nouveauCode = rep.optString("code_prestataire"); val nouvelleIdentite = rep.optString("identite_prestataire")
                val res = rep.optJSONArray("resultats"); val reussies = HashSet<String>(); val echecs = ArrayList<String>(); var rapproches = 0
                if (res != null) for (i in 0 until res.length()) {
                    val o = res.getJSONObject(i); val cle = "${o.optString("reference")}|${o.optString("code_produit")}"
                    if (o.optBoolean("ok")) { reussies.add(cle); if (o.optString("rapprochement") == "mis_a_jour") rapproches++ } else echecs.add("${o.optString("reference")} : ${o.optString("message")}")
                }
                majRegistre { x ->
                    val lignes = x.lignes.map { l -> if (l.cle in x.selection && "${l.reference}|${l.codeProduit}" in reussies) l.copy(codePrestataire = nouveauCode, identitePrestataire = nouvelleIdentite, prestataire = nouvelleIdentite.ifBlank { nouveauCode }) else l }
                    x.copy(lignes = lignes, selection = emptySet(), correction = false)
                }
                dire(if (echecs.isEmpty()) "✔ Prestataire corrigé sur ${reussies.size} ligne(s) ; rapprochement des honoraires mis à jour sur $rapproches." else "${reussies.size} ligne(s) corrigée(s), ${echecs.size} en échec : ${echecs.take(2).joinToString(" ; ")}")
            } catch (e: Exception) { gerer(e) } finally { maj { it.copy(enCours = false) } }
        }
    }

    // ------------------------------------------------------------------------------------------------------------ paramètres
    /** Enregistre les adresses et le mode ; refuse une adresse non sécurisée (http:// hors réseau local). */
    // Lot M11 : plus de « sauverParametres » : le mode de connexion et l'adresse du serveur local sont réglés par le super-administrateur dans SAWALI
    // (règle du propriétaire, 28/11/2026 : la configuration d'un téléphone se fait uniquement à partir des données remontées à SAWALI).
}


// ---------------------------------------------------------------------------------------------------------------- lot M10 : choix de la zone (logique pure, testée)
/** Écran à afficher après un statut : un appareil autorisé à plusieurs zones passe par « Choisir la zone » tant que la zone n'est pas confirmée. */
fun ecranApresStatut(actuel: Ecran, s: StatutAppareil, zoneConfirmee: Boolean): Ecran = when {
    !s.autorise -> Ecran.ATTENTE_AUTORISATION
    s.zones.isNotEmpty() && !zoneConfirmee -> Ecran.CHOIX_ZONE
    actuel == Ecran.DEMARRAGE || actuel == Ecran.ATTENTE_AUTORISATION || actuel == Ecran.CHOIX_ZONE -> Ecran.CONNEXION
    else -> actuel
}

/** Zone proposée à l'écran de choix : la dernière choisie si elle est encore dans la liste, sinon la première (zone principale). */
fun zoneProposee(s: StatutAppareil?, derniere: String): String {
    val zones = s?.zones.orEmpty()
    return zones.firstOrNull { it.zone == derniere }?.zone ?: zones.firstOrNull()?.zone ?: (s?.zone ?: "")
}

/** Lot M11 : message affiché quand Internet manque et que le profil chiffré de l'appareil est absent ou illisible. */
const val MESSAGE_SANS_PROFIL = "Sans Internet et sans profil de l'appareil enregistré sur ce téléphone : aucune connexion possible. Connectez le téléphone à Internet une fois pour recevoir son profil de SAWALI."
