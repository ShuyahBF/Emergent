package bf.sawali.assistance

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp
import org.json.JSONObject
import kotlin.concurrent.thread

/** Écran unique : rattachement par WhatsApp, puis état de l'appareil et réglages Android nécessaires (rien d'autre n'est modifiable ici). */
class Principal : Activity() {
    private lateinit var stockage: Stockage
    private var telephone = ""
    private var codeDemande = false

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        stockage = Stockage(this)
        window.statusBarColor = Ui.NUIT
    }

    override fun onResume() {
        super.onResume()
        dessiner()
        if (stockage.jeton != null) { ServiceVeille.demarrer(this); relireAbonnement() }
    }

    private fun message(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    private fun dessiner() {
        val page = Ui.colonne(this).apply { setBackgroundColor(Ui.FOND) }
        page.addView(Ui.colonne(this).apply {
            setBackgroundColor(Ui.NUIT)
            setPadding(dp(20), dp(22), dp(20), dp(20))
            addView(Ui.texte(context, "SAWALI Assistance", 24f, android.graphics.Color.WHITE, true))
            addView(Ui.texte(context, "Dépannage à distance de votre téléphone ou tablette", 13f, android.graphics.Color.parseColor("#93C5FD")))
        })
        val corps = Ui.colonne(this).apply { setPadding(dp(16), dp(16), dp(16), dp(24)) }
        if (stockage.jeton == null) rattachement(corps) else tableau(corps)
        pilotage(corps)
        corps.addView(Ui.texte(this, "Version ${BuildConfig.VERSION_NAME} · compilée le ${BuildConfig.DATE_COMPILATION} (UTC)", 12f, Ui.GRIS))
        page.addView(corps)
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.FOND); isFillViewport = true; fitsSystemWindows = true; addView(page) })
    }

    /** Piloter d'autres appareils : disponible que cet appareil soit rattaché ou non. */
    private fun pilotage(corps: LinearLayout) {
        corps.addView(Ui.carte(this, "🎮 Piloter À Distance", Ui.NUIT).apply {
            addView(Ui.texte(context, "Prenez la main sur un appareil ou un ordinateur. La personne présente devant l'appareil doit accepter."))
            addView(Ui.bouton(context, "📱 Mes Appareils (Abonné)") { piloter("/piloter") })
            addView(Ui.bouton(context, "🛠️ Support SAWALI (Technicien)", Ui.NUIT) { piloter("/admin/controle-distance") })
        })
    }

    private fun piloter(chemin: String) = startActivity(Intent(this, Pilotage::class.java).putExtra("chemin", chemin))

    private fun rattachement(corps: LinearLayout) {
        val carte = Ui.carte(this, "📲 Rattacher cet appareil", etat = false, mot = "Non rattaché")
        carte.addView(Ui.texte(this, "Saisissez le numéro WhatsApp de votre abonnement SAWALI : un code à 6 chiffres vous y sera envoyé."))
        val numero = Ui.champ(this, "+226 70 00 00 00", InputType.TYPE_CLASS_PHONE).apply { setText(telephone) }
        carte.addView(numero)
        carte.addView(Ui.bouton(this, if (codeDemande) "🔁 Renvoyer Un Code" else "✉️ Recevoir Le Code") { b ->
            telephone = numero.text.toString().trim()
            if (telephone.length < 8) { message("Numéro WhatsApp incomplet."); return@bouton }
            envoyer(b, "Demande du code en cours…", "/cad/streamer/code", JSONObject().put("telephone", telephone)) { r ->
                message(r.corps.optString("message", "Code demandé."))
                codeDemande = true; dessiner()
            }
        })
        if (codeDemande) {
            val code = Ui.champ(this, "Code reçu sur WhatsApp", InputType.TYPE_CLASS_NUMBER)
            carte.addView(code)
            carte.addView(Ui.bouton(this, "✔️ Rattacher", Ui.VERT) { b ->
                val d = JSONObject().put("telephone", telephone).put("code", code.text.toString().trim()).put("empreinte", stockage.empreinte)
                    .put("nom", "${Build.MANUFACTURER.replaceFirstChar { it.uppercase() }} ${Build.MODEL}").put("modele", Build.MODEL)
                    .put("android", Build.VERSION.RELEASE).put("version", BuildConfig.VERSION_NAME)
                envoyer(b, "Rattachement en cours…", "/cad/streamer/rattacher", d) { r ->
                    stockage.jeton = r.corps.getString("jeton")
                    noterCompte(r.corps.optJSONObject("compte"))
                    message("Appareil rattaché.")
                    codeDemande = false
                    ServiceVeille.demarrer(this)
                    dessiner()
                }
            })
        }
        corps.addView(carte)
        corps.addView(Ui.carte(this, "🛡️ Vous gardez la main", Ui.VERT).apply {
            addView(Ui.texte(context, "• Chaque prise en main attend votre accord.\n• Un bandeau reste visible tant que votre écran est vu.\n• Vous pouvez arrêter à tout moment.\n• Personne ne doit vous demander votre code WhatsApp par téléphone."))
        })
    }

    private fun tableau(corps: LinearLayout) {
        corps.addView(Ui.carte(this, "📱 Appareil rattaché", Ui.VERT, true, "Actif").apply {
            addView(Ui.texte(context, stockage.abonne, 18f, Ui.NUIT, true))
            addView(Ui.texte(context, "Formule ${stockage.formule.replaceFirstChar { it.uppercase() }} · jusqu'au ${dateFr(stockage.echeance)}", 13f, Ui.GRIS))
            addView(Ui.texte(context, "Cet appareil attend les demandes d'assistance.", 14f))
        })
        val acces = ServiceAcces.active()
        corps.addView(Ui.carte(this, "👆 Contrôle tactile à distance", if (acces) Ui.VERT else Ui.ORANGE, acces, if (acces) "Activé" else "Désactivé").apply {
            addView(Ui.texte(context, if (acces) "Activé : le technicien peut toucher l'écran pendant une séance que vous acceptez."
                else "Désactivé : le technicien pourra seulement VOIR votre écran."))
            addView(Ui.bouton(context, if (acces) "⚙️ Réglages D'accessibilité" else "➡️ Activer Le Contrôle", if (acces) Ui.GRIS else Ui.ORANGE) { expliquerAcces() })
            // Android 13+ grise l'accessibilité d'une application installée hors Play Store tant qu'elle n'est pas autorisée
            if (!acces && Build.VERSION.SDK_INT >= 33) {
                addView(Ui.texte(context, "Ligne grisée « paramètres restreints » ? 1. Touchez-la une fois. 2. Ici : « Fiche De L'application », menu ⋮, « Autoriser les paramètres restreints ». 3. Recommencez « Activer Le Contrôle ».", 12f, Ui.GRIS).apply { setPadding(0, dp(8), 0, 0) })
                addView(Ui.bouton(context, "ℹ️ Fiche De L'application", Ui.GRIS) { ouvrir(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) })
            }
        })
        val reveil = getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)
        val notifs = Build.VERSION.SDK_INT < 33 || checkSelfPermission("android.permission.POST_NOTIFICATIONS") == android.content.pm.PackageManager.PERMISSION_GRANTED
        corps.addView(Ui.carte(this, "🔔 Recevoir les demandes", if (reveil && notifs) Ui.VERT else Ui.ORANGE, reveil && notifs, if (reveil && notifs) "Activé" else "À régler").apply {
            addView(Ui.texte(context, if (notifs) "Notifications autorisées." else "Notifications refusées : vous ne verrez pas les demandes."))
            if (!notifs) addView(Ui.bouton(context, "🔔 Autoriser Les Notifications", Ui.ORANGE) { requestPermissions(arrayOf("android.permission.POST_NOTIFICATIONS"), 1) })
            addView(Ui.texte(context, if (reveil) "Économie de batterie désactivée pour l'application." else "L'économie de batterie peut retarder les demandes (choisissez « Sans restriction »)."))
            if (!reveil) addView(Ui.bouton(context, "🔋 Réglage De La Batterie", Ui.ORANGE) { ouvrir(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) })
            addView(Ui.texte(context, if (stockage.eveil) "Joignable écran éteint : oui (consomme un peu plus de batterie)."
                else "Joignable écran éteint : non. L'appareil passe « Hors ligne » quand il s'endort.").apply { setPadding(0, dp(8), 0, 0) })
            addView(Ui.bouton(context, if (stockage.eveil) "🌙 Économiser La Batterie" else "☀️ Rester Joignable", Ui.GRIS) {
                stockage.eveil = !stockage.eveil
                ServiceVeille.demarrer(this@Principal)
                message(if (stockage.eveil) "Enregistré : l'appareil reste joignable." else "Enregistré : économie de batterie.")
                dessiner()
            })
        })
        val choisi = nomDossierChoisi()
        corps.addView(Ui.carte(this, "📁 Fichiers", etat = choisi != null, mot = if (choisi != null) "Dossier choisi" else "Aucun dossier").apply {
            addView(Ui.texte(context, if (choisi == null)
                "Les fichiers envoyés par le support arrivent dans Téléchargements › « Reçu du support SAWALI ». Le technicien ne voit aucun autre dossier."
                else "Les fichiers envoyés par le support arrivent dans votre dossier :"))
            if (choisi != null) {
                addView(Ui.texte(context, "📂 $choisi", 16f, Ui.NUIT, true).apply { setPadding(0, dp(6), 0, dp(6)) })
                addView(Ui.texte(context, "Le technicien peut voir et récupérer le contenu de ce dossier pendant une séance « Contrôler ».", 13f, Ui.GRIS))
            }
            addView(Ui.bouton(context, if (stockage.dossierPartage == null) "📂 Choisir Un Dossier" else "📂 Changer De Dossier") {
                startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), 2)
            })
            if (stockage.dossierPartage != null) addView(Ui.bouton(context, "✖️ Ne Plus Partager", Ui.GRIS) { libererDossier(); dessiner() })
        })
        corps.addView(Ui.bouton(this, "🔌 Détacher Cet Appareil", Ui.ROUGE) {
            AlertDialog.Builder(this).setTitle("Détacher cet appareil ?")
                .setMessage("Il ne pourra plus être assisté tant qu'il n'aura pas été rattaché à nouveau.")
                .setPositiveButton("Détacher") { _, _ -> detacher() }.setNegativeButton("Annuler", null).show()
        })
    }

    private fun expliquerAcces() {
        AlertDialog.Builder(this).setTitle("Service d'accessibilité")
            .setMessage("SAWALI Assistance utilise le service d'accessibilité d'Android pour que le technicien puisse toucher l'écran et saisir du texte, " +
                "UNIQUEMENT pendant une séance que vous avez acceptée en mode « Contrôler ». Rien n'est enregistré sur l'appareil.\n\n" +
                "Dans l'écran suivant : « Applications téléchargées » (ou « Applications installées ») › faites défiler JUSQU'EN BAS › « SAWALI Assistance » › activer.\n\n" +
                "Ligne grisée (« paramètres restreints ») ? Touchez-la une fois, revenez ici, « Fiche De L'application » › menu ⋮ › « Autoriser les paramètres restreints », puis recommencez.")
            .setPositiveButton("Continuer") { _, _ -> ouvrir(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
            .setNegativeButton("Pas maintenant", null).show()
    }

    private fun ouvrir(i: Intent) = try { startActivity(i) } catch (e: Exception) { message("Réglage introuvable sur cet appareil.") }

    /** Chemin lisible du dossier choisi (ex. « Documents/Support »), ou null s'il n'y en a pas. */
    private fun nomDossierChoisi(): String? {
        val uri = stockage.dossierPartage?.let { Uri.parse(it) } ?: return null
        return try {
            val id = android.provider.DocumentsContract.getTreeDocumentId(uri)
            id.substringAfter(':').ifBlank { id.substringBefore(':') }
        } catch (e: Exception) { "Dossier choisi" }
    }

    private fun libererDossier() {
        stockage.dossierPartage?.let {
            try { contentResolver.releasePersistableUriPermission(Uri.parse(it), Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) } catch (e: Exception) { }
        }
        stockage.dossierPartage = null
    }

    override fun onActivityResult(code: Int, resultat: Int, data: Intent?) {
        val uri = data?.data
        if (code == 2 && resultat == RESULT_OK && uri != null) {
            libererDossier()
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            stockage.dossierPartage = uri.toString()
        }
    }

    private fun envoyer(bouton: View, attente: String, chemin: String, corps: JSONObject, suite: (Api.Reponse) -> Unit) {
        bouton.isEnabled = false
        message(attente)
        thread {
            val r = Api.appel(chemin, corps)
            runOnUiThread {
                bouton.isEnabled = true
                if (r.ok) suite(r) else message(r.motif("Demande refusée."))
            }
        }
    }

    private fun noterCompte(c: JSONObject?) {
        stockage.abonne = c?.optString("nom").orEmpty()
        stockage.formule = c?.optString("formule").orEmpty()
        stockage.echeance = c?.optString("echeance").orEmpty()
    }

    private fun relireAbonnement() {
        val jeton = stockage.jeton ?: return
        thread {
            val r = Api.appel("/cad/streamer/etat", jeton = jeton)
            runOnUiThread {
                if (r.ok) {
                    val avant = stockage.abonne + stockage.formule + stockage.echeance
                    noterCompte(r.corps.optJSONObject("compte"))
                    if (avant != stockage.abonne + stockage.formule + stockage.echeance) dessiner()
                } else if (r.code == 401) {
                    stockage.oublier(); ServiceVeille.arreter(this); dessiner()
                    message("Cet appareil n'est plus rattaché à un abonnement actif.")
                }
            }
        }
    }

    private fun detacher() {
        val jeton = stockage.jeton ?: return
        thread {
            val r = Api.appel("/cad/streamer/detacher", JSONObject(), jeton)
            runOnUiThread {
                if (r.ok || r.code == 401) { libererDossier(); stockage.oublier(); ServiceVeille.arreter(this); message("Appareil détaché."); dessiner() }
                else message(r.motif("Détachement impossible."))
            }
        }
    }

    private fun dateFr(iso: String) = iso.split("-").let { if (it.size == 3) "${it[2]}/${it[1]}/${it[0]}" else iso }
}
