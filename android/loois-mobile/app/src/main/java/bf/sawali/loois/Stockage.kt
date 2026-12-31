package bf.sawali.loois

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Stockage local de Loois mobile.
 * - Réglages simples (adresses, mode) : préférences de l'application.
 * - SECRETS (jeton de l'appareil) : chiffrés par une clé AES-256 gardée dans le coffre Android (Keystore) ; la clé ne quitte jamais le téléphone.
 * Le mot de passe de l'utilisateur n'est JAMAIS stocké (ni session, ni mémorisation).
 */
class Stockage(contexte: Context) {
    private val prefs = contexte.getSharedPreferences("loois_mobile", Context.MODE_PRIVATE)

    /** Adresse de SAWALI (SQL distantes par Internet). */
    var urlSawali: String
        get() = prefs.getString("url_sawali", null) ?: BuildConfig.URL_SAWALI_PAR_DEFAUT
        set(v) = prefs.edit().putString("url_sawali", v.trim().trimEnd('/')).apply()

    /** Adresse du serveur local (réseau de l'entreprise), vide = non définie. */
    var urlLocale: String
        get() = prefs.getString("url_locale", "") ?: ""
        set(v) = prefs.edit().putString("url_locale", v.trim().trimEnd('/')).apply()

    /** Mode de connexion : "auto" (Internet si détecté, sinon serveur local), "internet" ou "local". */
    var mode: String
        get() = prefs.getString("mode", "auto") ?: "auto"
        set(v) = prefs.edit().putString("mode", v).apply()

    /** Lot M17.1 : durées maximales (en jours) d'un document de caisse, réglées dans Paramètres → Documents de caisse (préférence de l'appareil, sans lien avec le serveur). */
    var joursMaxHistorique: Int
        get() = prefs.getInt("jours_max_historique", JOURS_PAR_DEFAUT).coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE)
        set(v) = prefs.edit().putInt("jours_max_historique", v.coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE)).apply()
    var joursMaxSansFacture: Int
        get() = prefs.getInt("jours_max_sans_facture", JOURS_PAR_DEFAUT).coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE)
        set(v) = prefs.edit().putInt("jours_max_sans_facture", v.coerceIn(JOURS_MIN_REGLABLE, JOURS_MAX_REGLABLE)).apply()

    var appareilId: String
        get() = prefs.getString("appareil_id", "") ?: ""
        set(v) = prefs.edit().putString("appareil_id", v).apply()

    /** Jeton secret de l'appareil (rendu une seule fois par SAWALI à l'enregistrement). */
    var jeton: String?
        get() = lireSecret("jeton")
        set(v) { if (v == null) prefs.edit().remove("jeton").apply() else ecrireSecret("jeton", v) }

    /** Adresses des passerelles locales du client, reçues de SAWALI dans le statut (une par ligne) : l'utilisateur n'a rien à saisir. */
    var serveursLocaux: List<String>
        get() = (prefs.getString("serveurs_locaux", "") ?: "").split("\n").map { it.trim() }.filter { it.isNotEmpty() }
        set(v) = prefs.edit().putString("serveurs_locaux", v.joinToString("\n")).apply()

    /** Ticket local de l'appareil (72 h, signé par SAWALI) : prouve à la passerelle, sans Internet, que l'appareil est autorisé. Chiffré comme le jeton. */
    var ticketLocal: String?
        get() = lireSecret("ticket_local")
        set(v) { if (v.isNullOrBlank()) prefs.edit().remove("secret_ticket_local").apply() else ecrireSecret("ticket_local", v) }

    /** Lot M10 : zone choisie au lancement (téléphone à plusieurs zones) ; vide = zone principale de l'appareil. Envoyée à SAWALI dans l'en-tête X-Zone. */
    /** Lot M22.5 — préparation de document lancée sur SAWALI et pas encore récupérée (JSON : genre, id, période, format) ; "" = aucune. Aucune donnée de patient. */
    var preparationEnAttente: String
        get() = prefs.getString("preparation_en_attente", "") ?: ""
        set(v) = prefs.edit().putString("preparation_en_attente", v).apply()

    var zoneChoisie: String
        get() = prefs.getString("zone_choisie", "") ?: ""
        set(v) = prefs.edit().putString("zone_choisie", v.trim()).apply()

    /** Dernier statut connu (zone, base, utilisateur — rien de secret) : permet de se connecter sans Internet. */
    var dernierStatut: String
        // Lot M11 : profil de l'appareil CHIFFRÉ (Keystore Android, AES-GCM) ; l'ancien statut en clair est effacé. Illisible = vide (aucune connexion sans Internet).
        get() = lireSecret("profil_appareil") ?: ""
        set(v) { prefs.edit().remove("dernier_statut").apply(); if (v.isBlank()) prefs.edit().remove("secret_profil_appareil").apply() else ecrireSecret("profil_appareil", v) }

    // ---------------------------------------------------------------- mémorisation PAR ZONE (lot M4) : jamais de mot de passe
    /** Ce qui est mémorisé pour cette zone (dernier identifiant, méthodes rapides, réglages réseau). */
    fun profil(zone: String): ProfilZone = profilDepuisJson(prefs.getString("zone_" + cleZone(zone), null))
    fun enregistrerProfil(zone: String, p: ProfilZone) = prefs.edit().putString("zone_" + cleZone(zone), profilVersJson(p)).apply()
    fun modifierProfil(zone: String, f: (ProfilZone) -> ProfilZone) = enregistrerProfil(zone, f(profil(zone)))

    /** Secret biométrique (déjà chiffré par une clé que seule l'empreinte déverrouille) d'un identifiant de cette zone. */
    fun secretBiometrique(zone: String, login: String): String? = prefs.getString("bio_${cleZone(zone)}_${login.uppercase()}", null)
    fun ecrireSecretBiometrique(zone: String, login: String, v: String?) {
        val cle = "bio_${cleZone(zone)}_${login.uppercase()}"
        if (v == null) prefs.edit().remove(cle).apply() else prefs.edit().putString(cle, v).apply()
    }

    fun oublierAppareil() { prefs.edit().remove("jeton").remove("appareil_id").remove("secret_ticket_local").remove("serveurs_locaux").remove("dernier_statut").remove("secret_profil_appareil").apply() }

    // ---------------------------------------------------------------- secrets chiffrés (AES-GCM, clé dans le Keystore Android)
    private fun cle(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        g.init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
        return g.generateKey()
    }

    private fun ecrireSecret(nom: String, valeur: String) {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, cle()) }
        val brut = c.iv + c.doFinal(valeur.toByteArray(Charsets.UTF_8))
        prefs.edit().putString("secret_$nom", Base64.encodeToString(brut, Base64.NO_WRAP)).apply()
    }

    private fun lireSecret(nom: String): String? = try {
        val brut = Base64.decode(prefs.getString("secret_$nom", null) ?: return null, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, cle(), GCMParameterSpec(128, brut.copyOfRange(0, 12))) }
        String(c.doFinal(brut.copyOfRange(12, brut.size)), Charsets.UTF_8)
    } catch (e: Exception) { null }   // clé perdue (réinitialisation du téléphone…) : l'appareil devra se ré-enregistrer

    private companion object { const val ALIAS = "loois_mobile_cle" }
}
