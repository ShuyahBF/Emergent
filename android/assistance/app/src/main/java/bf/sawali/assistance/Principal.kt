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
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Toast
import bf.sawali.assistance.Ui.dp
import org.json.JSONObject
import kotlin.concurrent.thread

/** Écran principal, en onglets : l'appareil (ou son rattachement), les réglages Android nécessaires, le dossier de fichiers et le pilotage. */
class Principal : Activity() {
    private lateinit var stockage: Stockage
    private var telephone = ""
    private var codeDemande = false
    private var onglet = "appareil"   // onglet affiché, gardé quand l'écran est redessiné ou recréé

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        stockage = Stockage(this)
        window.statusBarColor = Ui.NUIT
        courante = this
        etat?.getString("onglet")?.let { onglet = it }
    }

    override fun onSaveInstanceState(etat: Bundle) { super.onSaveInstanceState(etat); etat.putString("onglet", onglet) }

    override fun onResume() {
        super.onResume()
        dessiner()
        if (stockage.jeton != null) { ServiceVeille.demarrer(this); relireAbonnement() }
        MiseAJour.verifier(this, ouverture = true)   // ouvrir l'application suffit à chercher la nouvelle version
    }

    private fun message(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    /** Autorisations Android utiles aux demandes d'assistance. */
    private fun reveilPermis() = getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)
    private fun notificationsPermises() = Build.VERSION.SDK_INT < 33 ||
        checkSelfPermission("android.permission.POST_NOTIFICATIONS") == android.content.pm.PackageManager.PERMISSION_GRANTED

    private fun dessiner() {
        val rattache = stockage.jeton != null
        // Un onglet par domaine ; avant le rattachement, seuls « Rattacher » et « Piloter » ont un sens
        val onglets = if (rattache) listOf(
            Ui.Onglet("appareil", R.drawable.ic_telephone, "Appareil"),
            Ui.Onglet("reglages", R.drawable.ic_reglages, "Réglages", !(ServiceAcces.active() && reveilPermis() && notificationsPermises())),
            Ui.Onglet("fichiers", R.drawable.ic_dossier, "Fichiers"),
            Ui.Onglet("piloter", R.drawable.ic_appareils, "Piloter"),
        ) else listOf(
            Ui.Onglet("appareil", R.drawable.ic_telephone, "Rattacher"),
            Ui.Onglet("piloter", R.drawable.ic_appareils, "Piloter"),
        )
        if (onglets.none { it.code == onglet }) onglet = "appareil"

        val page = Ui.colonne(this).apply { setBackgroundColor(Ui.FOND) }
        page.addView(Ui.colonne(this).apply {
            setBackgroundColor(Ui.NUIT)
            setPadding(dp(20), dp(18), dp(20), dp(14))
            addView(Ui.texte(context, "SAWALI Assistance", 22f, android.graphics.Color.WHITE, true))
            addView(Ui.texte(context, "Dépannage à distance de votre téléphone ou tablette", 13f, android.graphics.Color.parseColor("#93C5FD")))
        })
        page.addView(Ui.onglets(this, onglets, onglet) { onglet = it; dessiner() })

        val corps = Ui.colonne(this).apply { setPadding(dp(16), dp(16), dp(16), dp(16)) }
        if (rattache && onglet != "piloter") rappelControle(corps)
        if (onglet != "piloter" && MiseAJour.enAttente > 0) corps.addView(Ui.carte(this, "⬇️ Une nouvelle version est prête", Ui.BLEU).apply {
            addView(Ui.texte(context, "Touchez « Mettre À Jour », puis acceptez l'installation. Si Android le demande, autorisez cette application à installer.", 18f))
            addView(Ui.rangee(context, Ui.picto(context, R.drawable.ic_ok, "Mettre À Jour", Ui.BLEU) {
                Toast.makeText(context, "Patientez…", Toast.LENGTH_SHORT).show()
                MiseAJour.verifier(context, aLaDemande = true)
            }))
        })
        when (onglet) {
            "reglages" -> reglages(corps)
            "fichiers" -> fichiers(corps)
            "piloter" -> pilotage(corps)
            else -> if (rattache) appareil(corps) else rattachement(corps)
        }
        page.addView(corps, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        // Pied de fenêtre : la version, puis — tout en bas de l'onglet « Appareil » — le détachement
        val pied = Ui.colonne(this).apply { setPadding(dp(16), 0, dp(16), dp(14)); gravity = Gravity.CENTER_HORIZONTAL }
        pied.addView(Ui.texte(this, "Version ${BuildConfig.VERSION_NAME} · compilée le ${BuildConfig.DATE_COMPILATION} (UTC)", 11f, Ui.GRIS)
            .apply { gravity = Gravity.CENTER })
        if (rattache && onglet == "appareil")
            pied.addView(Ui.rangee(this, Ui.picto(this, R.drawable.ic_detacher, "Détacher Cet Appareil", Ui.ROUGE) { confirmerDetachement() }))
        page.addView(pied)
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.FOND); isFillViewport = true; fitsSystemWindows = true; addView(page) })
    }

    private fun pilotage(corps: LinearLayout) {
        corps.addView(Ui.carte(this, "🎮 Piloter À Distance", Ui.NUIT).apply {
            addView(Ui.texte(context, "Prenez la main sur un appareil ou un ordinateur. La personne présente devant l'appareil doit accepter."))
            addView(Ui.rangee(context,
                Ui.picto(context, R.drawable.ic_appareils, "Mes Appareils (Abonné)") { piloter("/piloter") },
                Ui.picto(context, R.drawable.ic_support, "Support SAWALI (Technicien)", Ui.NUIT) { piloter("/admin/controle-distance") }))
        })
    }

    private fun piloter(chemin: String) = startActivity(Intent(this, Pilotage::class.java).putExtra("chemin", chemin))

    private var codeSaisi = ""

    /** Recopie chaque frappe : la saisie survit quand on revient dans l'application après avoir lu le code ailleurs. */
    private fun suivre(garder: (String) -> Unit) = object : android.text.TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, d: Int, c: Int, a: Int) {}
        override fun onTextChanged(s: CharSequence?, d: Int, b: Int, c: Int) {}
        override fun afterTextChanged(s: android.text.Editable?) { garder(s?.toString().orEmpty()) }
    }

    private fun rattachement(corps: LinearLayout) {
        val carte = Ui.carte(this, "📲 Rattacher cet appareil", etat = false, mot = "Non rattaché")
        carte.addView(Ui.texte(this, "Saisissez le numéro WhatsApp de votre abonnement SAWALI : un code à 6 chiffres vous y sera envoyé."))
        val numero = Ui.champ(this, "+226 70 00 00 00", InputType.TYPE_CLASS_PHONE).apply { setText(telephone) }
        numero.addTextChangedListener(suivre { telephone = it.trim() })   // gardé si l'écran est redessiné
        carte.addView(numero)
        carte.addView(Ui.rangee(this, Ui.picto(this, if (codeDemande) R.drawable.ic_renvoyer else R.drawable.ic_envoyer,
            if (codeDemande) "Renvoyer Un Code" else "Recevoir Le Code") { b ->
            telephone = numero.text.toString().trim()
            if (telephone.length < 8) { message("Numéro WhatsApp incomplet."); return@picto }
            envoyer(b, "Demande du code en cours…", "/cad/streamer/code", JSONObject().put("telephone", telephone)) { r ->
                message(r.corps.optString("message", "Code demandé."))
                codeDemande = true; dessiner()
            }
        }))
        // Le champ du code est TOUJOURS là : le code peut venir de WhatsApp ou de « Ajouter Un Appareil » sur /piloter (sans rien redemander)
        val code = Ui.champ(this, "Code à 6 chiffres", InputType.TYPE_CLASS_NUMBER).apply { setText(codeSaisi) }
        code.addTextChangedListener(suivre { codeSaisi = it })
        carte.addView(Ui.texte(this, "Code reçu sur WhatsApp, ou affiché par « Ajouter » sur la page « Mes Appareils » :"))
        carte.addView(code)
        run {
            carte.addView(Ui.rangee(this, Ui.picto(this, R.drawable.ic_valider, "Rattacher", Ui.VERT) { b ->
                telephone = numero.text.toString().trim()
                if (telephone.length < 8) { message("Numéro WhatsApp incomplet."); return@picto }
                if (code.text.toString().trim().length != 6) { message("Le code a 6 chiffres."); return@picto }
                val d = JSONObject().put("telephone", telephone).put("code", code.text.toString().trim()).put("empreinte", stockage.empreinte)
                    .put("nom", "${Build.MANUFACTURER.replaceFirstChar { it.uppercase() }} ${Build.MODEL}").put("modele", Build.MODEL)
                    .put("android", Build.VERSION.RELEASE).put("version", BuildConfig.VERSION_NAME)
                envoyer(b, "Rattachement en cours…", "/cad/streamer/rattacher", d) { r ->
                    stockage.jeton = r.corps.getString("jeton")
                    noterCompte(r.corps.optJSONObject("compte"))
                    message("Appareil rattaché.")
                    codeDemande = false
                    codeSaisi = ""
                    ServiceVeille.demarrer(this)
                    dessiner()
                    if (!ServiceAcces.active()) aideActivation()   // on guide tout de suite la personne
                }
            }))
        }
        corps.addView(carte)
        corps.addView(Ui.carte(this, "🛡️ Vous gardez la main", Ui.VERT).apply {
            addView(Ui.texte(context, "• Chaque prise en main attend votre accord.\n• Un bandeau reste visible tant que votre écran est vu.\n• Vous pouvez arrêter à tout moment.\n• Personne ne doit vous demander votre code WhatsApp par téléphone."))
        })
    }

    private fun appareil(corps: LinearLayout) {
        corps.addView(Ui.carte(this, "📱 Appareil rattaché", Ui.VERT, true, "Actif").apply {
            addView(Ui.texte(context, stockage.abonne, 18f, Ui.NUIT, true))
            addView(Ui.texte(context, "Formule ${stockage.formule.replaceFirstChar { it.uppercase() }} · jusqu'au ${dateFr(stockage.echeance)}", 13f, Ui.GRIS))
            addView(Ui.texte(context, "Cet appareil attend les demandes d'assistance.", 14f))
        })
    }

    private fun reglages(corps: LinearLayout) {
        val acces = ServiceAcces.active()
        corps.addView(Ui.carte(this, "👆 Contrôle tactile à distance", if (acces) Ui.VERT else Ui.ORANGE, acces, if (acces) "Activé" else "Désactivé").apply {
            addView(Ui.texte(context, if (acces) "Activé : le technicien peut toucher l'écran pendant une séance que vous acceptez."
                else "Désactivé : le technicien pourra seulement VOIR votre écran."))
            val actions = mutableListOf<View>(Ui.picto(context, if (acces) R.drawable.ic_reglages else R.drawable.ic_controle,
                if (acces) "Accessibilité" else "Activer Le Contrôle", if (acces) Ui.GRIS else Ui.ORANGE) { aideActivation() })
            addView(Ui.rangee(context, *actions.toTypedArray()))
        })
        val reveil = reveilPermis()
        val notifs = notificationsPermises()
        corps.addView(Ui.carte(this, "🔔 Recevoir les demandes", if (reveil && notifs) Ui.VERT else Ui.ORANGE, reveil && notifs, if (reveil && notifs) "Activé" else "À régler").apply {
            addView(Ui.texte(context, if (notifs) "Notifications autorisées." else "Notifications refusées : vous ne verrez pas les demandes."))
            addView(Ui.texte(context, if (reveil) "Économie de batterie désactivée pour l'application." else "L'économie de batterie peut retarder les demandes (choisissez « Sans restriction »)."))
            addView(Ui.texte(context, if (stockage.eveil) "Joignable écran éteint : oui (consomme un peu plus de batterie)."
                else "Joignable écran éteint : non. L'appareil passe « Hors ligne » quand il s'endort.").apply { setPadding(0, dp(8), 0, 0) })
            val actions = mutableListOf<View>()
            if (!notifs) actions.add(Ui.picto(context, R.drawable.ic_cloche, "Autoriser Les Notifications", Ui.ORANGE) { requestPermissions(arrayOf("android.permission.POST_NOTIFICATIONS"), 1) })
            if (!reveil) actions.add(Ui.picto(context, R.drawable.ic_batterie, "Réglage Batterie", Ui.ORANGE) { ouvrir(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) })
            actions.add(Ui.picto(context, if (stockage.eveil) R.drawable.ic_lune else R.drawable.ic_soleil,
                if (stockage.eveil) "Économiser La Batterie" else "Rester Joignable", Ui.GRIS) {
                stockage.eveil = !stockage.eveil
                ServiceVeille.demarrer(this@Principal)
                message(if (stockage.eveil) "Enregistré : l'appareil reste joignable." else "Enregistré : économie de batterie.")
                dessiner()
            })
            addView(Ui.rangee(context, *actions.toTypedArray()))
        })
    }

    private fun fichiers(corps: LinearLayout) {
        val choisi = nomDossierChoisi()
        corps.addView(Ui.carte(this, "📁 Fichiers", etat = choisi != null, mot = if (choisi != null) "Dossier choisi" else "Aucun dossier").apply {
            addView(Ui.texte(context, if (choisi == null)
                "Les fichiers envoyés par le support arrivent dans Téléchargements › « Reçu du support SAWALI ». Le technicien ne voit aucun autre dossier."
                else "Les fichiers envoyés par le support arrivent dans votre dossier :"))
            if (choisi != null) {
                addView(Ui.texte(context, "📂 $choisi", 16f, Ui.NUIT, true).apply { setPadding(0, dp(6), 0, dp(6)) })
                addView(Ui.texte(context, "Le technicien peut voir et récupérer le contenu de ce dossier pendant une séance « Contrôler ».", 13f, Ui.GRIS))
            }
            val actions = mutableListOf<View>(Ui.picto(context, R.drawable.ic_dossier,
                if (stockage.dossierPartage == null) "Choisir Un Dossier" else "Changer De Dossier") {
                startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), 2)
            })
            if (stockage.dossierPartage != null) actions.add(Ui.picto(context, R.drawable.ic_fermer, "Ne Plus Partager", Ui.GRIS) { libererDossier(); dessiner() })
            addView(Ui.rangee(context, *actions.toTypedArray()))
        })
    }

    private fun confirmerDetachement() {
        AlertDialog.Builder(this).setTitle("Détacher cet appareil ?")
            .setMessage("Il ne pourra plus être assisté tant qu'il n'aura pas été rattaché à nouveau.")
            .setPositiveButton("Détacher") { _, _ -> detacher() }.setNegativeButton("Annuler", null).show()
    }

    private fun aideActivation() = startActivity(Intent(this, AideActivation::class.java))

    override fun onDestroy() {
        if (courante === this) courante = null
        super.onDestroy()
    }

    /** Contrôle éteint : en haut de chaque onglet, un grand rappel et un seul geste pour être guidé. */
    private fun rappelControle(corps: LinearLayout) {
        if (ServiceAcces.active()) return
        corps.addView(Ui.carte(this, "⚠️ Le contrôle à distance est désactivé", Ui.ORANGE).apply {
            addView(Ui.texte(context, "La personne qui vous aide ne pourra que regarder votre écran.", 18f))
            addView(Ui.rangee(context, Ui.picto(context, R.drawable.ic_controle, "Réparer, Pas À Pas", Ui.ORANGE) { aideActivation() }))
        })
    }

    companion object {
        /** La fenêtre principale ouverte, s'il y en a une. */
        private var courante: Principal? = null
        /** Début d'une séance : la fenêtre passe à l'arrière-plan (rien n'est fermé). */
        fun reduire() { courante?.moveTaskToBack(true) }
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
