package bf.sawali.assistance

import android.app.Activity
import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.widget.Toast
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/** Une séance acceptée : partage d'écran, liaison avec le technicien et exécution de ses commandes. Toujours visible, toujours arrêtable. */
class ServiceSeance : Service() {
    private val principal = Handler(Looper.getMainLooper())
    private var projection: MediaProjection? = null
    private var capture: Capture? = null
    private var ws: WebSocket? = null
    private var fichiers: Fichiers? = null
    private var direct: Direct? = null                       // liaison directe avec la console (fichiers)
    @Volatile private var fichiersEnDirect = false           // la dernière demande de fichiers est arrivée en direct
    @Volatile private var dernierSigne = 0L
    @Volatile private var iceRecus: org.json.JSONArray? = null   // serveurs donnés par SAWALI au début de la séance
    private var mesures: ScheduledExecutorService? = null
    private var veille: PowerManager.WakeLock? = null
    private var mode = "voir"
    private var technicien = "Le support"
    @Volatile private var terminee = false

    // Geste en cours (souris du technicien)
    private val trace = ArrayList<Pair<Float, Float>>()
    private var debutGeste = 0L
    private var dernierCurseur = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent == null) { stopSelf(); return START_NOT_STICKY }
        if (intent.action == ARRETER) { terminer("arrêtée par l'utilisateur du poste", prevenir = true); return START_NOT_STICKY }
        if (active) return START_NOT_STICKY
        val sid = intent.getStringExtra("sid") ?: return START_NOT_STICKY
        mode = intent.getStringExtra("mode") ?: "voir"
        technicien = intent.getStringExtra("technicien")?.takeIf { it.isNotBlank() } ?: "Le support"
        @Suppress("DEPRECATION") val donnees = intent.getParcelableExtra<Intent>("donnees") ?: return START_NOT_STICKY
        active = true
        terminee = false
        courante = this
        ServiceVeille.canaux(this)
        val n = notification("Préparation de la séance…")
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(3, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION) else startForeground(3, n)
            val g = getSystemService(MediaProjectionManager::class.java)
            val p = g.getMediaProjection(intent.getIntExtra("resultat", Activity.RESULT_CANCELED), donnees) ?: throw IllegalStateException()
            p.registerCallback(object : MediaProjection.Callback() {
                override fun onStop() = terminer("partage d'écran arrêté sur l'appareil", prevenir = true)
            }, principal)
            projection = p
        } catch (e: Exception) { terminer("partage d'écran impossible", prevenir = false); return START_NOT_STICKY }
        @Suppress("DEPRECATION")
        veille = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.SCREEN_DIM_WAKE_LOCK, "sawali:seance")
            .apply { acquire(12 * 3600_000L) }
        thread { accepter(sid) }
        return START_NOT_STICKY
    }

    private fun accepter(sid: String) {
        val jeton = Stockage(this).jeton
        val r = Api.appel("/controle-distance/poste/sessions/$sid/reponse", JSONObject().put("accepte", true).put("mode", mode), jeton)
        if (!r.ok || r.corps.optString("statut") != "acceptee") {
            annoncer(r.motif("La demande a expiré."))
            principal.post { terminer("demande expirée", prevenir = false) }
            return
        }
        mode = r.corps.optString("mode", mode)
        val cle = r.corps.getString("jeton")
        ws = Api.http.newWebSocket(Request.Builder().url(Api.WS).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                webSocket.send(JSONObject().put("type", "auth").put("role", "poste").put("session_id", sid).put("jeton", cle).toString())
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                try { traiter(JSONObject(text)) } catch (e: Exception) { }
            }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                val t = bytes.toByteArray()
                morceauRecu(t)
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { principal.post { terminer("séance terminée", false) } }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { principal.post { terminer("connexion perdue", false) } }
        })
    }

    private fun envoyer(m: JSONObject) { ws?.send(m.toString()) }

    private fun morceauRecu(t: ByteArray) {
        if (mode == "controler" && t.isNotEmpty() && t[0].toInt() == 2) try { fichiers?.morceau(t) } catch (e: Exception) { }
    }

    /** Tant qu'un transfert direct avance, SAWALI en est informé toutes les 30 s : la séance n'est pas coupée au milieu. */
    private fun signeDeTransfert() {
        val maintenant = System.currentTimeMillis()
        if (maintenant - dernierSigne < 30_000) return
        dernierSigne = maintenant
        envoyer(JSONObject().put("type", "fichier_direct").put("sens", "en_cours"))
    }

    private fun voieFichiers(): Fichiers.Voie {
        val d = direct
        return if (fichiersEnDirect && d != null && d.ouverte) Fichiers.Voie(true, { d.texte(it.toString()) }, { signeDeTransfert(); d.binaire(it) },
            { d.enAttente() }, { d.ouverte }) { sens, nom, taille -> envoyer(JSONObject().put("type", "fichier_direct").put("sens", sens).put("nom", nom).put("taille", taille)) }
        else Fichiers.Voie(false, { envoyer(it) }, { ws?.send(it.toByteString()) }, { ws?.queueSize() ?: 0L }, { true }) { _, _, _ -> }
    }

    /** Offre de liaison directe : acceptée seulement pendant une séance « Contrôler » (le même droit que les fichiers). */
    private fun proposerDirect(offre: String, ice: org.json.JSONArray?) {
        direct?.fermer()
        fichiersEnDirect = false
        direct = Direct(this, ice, repondre = { envoyer(JSONObject().put("type", "direct_reponse").put("sdp", it)) },
            surTexte = { s ->
                val m = JSONObject(s)
                if (m.optString("type").startsWith("fichier")) { fichiersEnDirect = true; commandeFichier(m) }   // rien d'autre par cette voie
            },
            surBinaire = { signeDeTransfert(); morceauRecu(it) }).also { it.accepter(offre) }
    }

    private fun commandeFichier(m: JSONObject) {
        if (mode != "controler") return
        when (m.optString("type")) {
            "fichiers_lister" -> fichiers?.lister(m.optString("chemin"))
            "fichier_demander" -> fichiers?.envoyer(m.optString("chemin"), m.optLong("depuis"), m.optLong("modifie"))
            "fichier_arreter" -> fichiers?.arreterEnvoi(m.optLong("id"))
            "fichier_debut" -> fichiers?.debut(m)
            "fichier_fin" -> fichiers?.fin(m.optLong("id"))
            "fichier_annuler" -> fichiers?.annuler(m.optLong("id"))
        }
    }

    private fun traiter(m: JSONObject) {
        val controle = mode == "controler"
        when (m.optString("type")) {
            "debut" -> { iceRecus = m.optJSONArray("ice"); principal.post { commencer() } }
            "fin", "erreur" -> principal.post { terminer(m.optString("motif", "séance terminée"), false) }
            "arreter" -> principal.post { terminer("arrêtée par le technicien", false) }
            "ping" -> envoyer(JSONObject().put("type", "pong").put("t", m.opt("t")))
            "qualite" -> capture?.let { it.qualite = m.optInt("valeur", 60).coerceIn(20, 95); it.imageComplete() }
            "echelle" -> capture?.let { it.echelle = m.optInt("valeur", 100).coerceIn(25, 100); it.imageComplete() }
            "image_complete", "choix_ecran" -> capture?.imageComplete()
            "infos_demander" -> envoyer(Infos(this).complet())
            // Discussion de la séance : notification avec réponse directe (rien n'est gardé)
            "message" -> m.optString("texte").take(500).takeIf { it.isNotBlank() }?.let { texte ->
                val ouverte = Discussion.ecouteur != null   // la fenêtre de discussion est déjà à l'écran
                Discussion.ajouter(false, texte)
                if (!ouverte) {
                    Reponse.afficher(this, technicien, texte)   // notification avec réponse écrite
                    ServiceAcces.instance?.montrerMessage(technicien, texte) { repondre(it) }   // et en grand à l'écran
                }
            }
            "applications_lister" -> if (controle) thread { envoyer(Applications.liste(this)) }
            "application_ouvrir" -> if (controle) {
                val ok = Applications.ouvrir(this, m.optString("paquet"))
                envoyer(JSONObject().put("type", "systeme_resultat").put("action", "application").put("ok", ok)
                    .put("detail", if (ok) "Application ouverte" else "Application impossible à ouvrir"))
            }
            "souris" -> if (controle) souris(m)
            "clavier" -> if (controle) clavier(m)
            "texte" -> if (controle) ServiceAcces.instance?.saisir(m.optString("texte").take(5000))
            "presse_papiers" -> if (controle) coller(m.optString("texte").take(500_000))
            // Android 10 et plus : une application en arrière-plan ne peut pas lire le presse-papiers
            "presse_papiers_demander" -> envoyer(JSONObject().put("type", "erreur").put("detail", "Android n'autorise pas la lecture du presse-papiers à distance."))
            "systeme" -> if (controle) {
                val a = m.optString("action")
                val ok = ServiceAcces.instance?.action(a) == true
                if (!ok || a == "verrouiller") envoyer(JSONObject().put("type", "systeme_resultat").put("action", a).put("ok", ok)
                    .put("detail", if (ok) "Appareil verrouillé" else "Action non disponible sur un appareil Android"))
            }
            "bloquer_entrees" -> envoyer(JSONObject().put("type", "entrees_bloquees").put("valeur", false)
                .put("detail", "Android ne permet pas de bloquer l'écran de la personne."))
            "fichiers_lister", "fichier_demander", "fichier_arreter", "fichier_debut", "fichier_fin", "fichier_annuler" -> {
                fichiersEnDirect = false
                commandeFichier(m)
            }
            "direct_offre" -> if (controle) { val ice = iceRecus; val offre = m.optString("sdp"); principal.post { proposerDirect(offre, ice) } }
        }
    }

    private fun commencer() {
        if (terminee || capture != null) return
        val p = projection ?: return
        fichiers = Fichiers(this) { voieFichiers() }
        Principal.reduire()   // la grande fenêtre de l'application s'efface : on voit l'écran tel qu'il est
        capture = Capture(this, p, { ws?.send(it.toByteString()) }, { ws?.queueSize() ?: 0 }) { l, h ->
            envoyer(JSONObject().put("type", "ecrans").put("actif", 0)
                .put("liste", JSONArray().put(JSONObject().put("index", 0).put("largeur", l).put("hauteur", h).put("principal", true))))
        }.also { it.demarrer() }
        val verbe = if (mode == "controler") "contrôle" else "voit"
        val depart = SystemClock.elapsedRealtime()
        getSystemService(android.app.NotificationManager::class.java).notify(3, notification("$technicien $verbe votre écran"))
        ServiceAcces.instance?.montrerBandeau(Logique.bandeau(technicien, mode == "controler")) { terminer("arrêtée par l'utilisateur du poste", true) }
        ServiceAcces.instance?.surFocus = { champ ->
            if (champ != dernierCurseur) { dernierCurseur = champ; envoyer(JSONObject().put("type", "curseur").put("forme", if (champ) "texte" else "fleche")) }
        }
        val infos = Infos(this)
        envoyer(infos.complet())
        mesures = Executors.newSingleThreadScheduledExecutor().also {
            it.scheduleWithFixedDelay({ try { envoyer(infos.perf()) } catch (e: Exception) { } }, 2, 2, TimeUnit.SECONDS)
        }
        Toast.makeText(this, "Séance d'assistance commencée", Toast.LENGTH_LONG).show()
    }

    // Coordonnées reçues en points de l'image envoyée → points réels de l'écran
    private fun point(m: JSONObject): Pair<Float, Float> {
        val c = capture ?: return Pair(0f, 0f)
        return Pair((m.optDouble("x", 0.0) * c.largeurReelle / c.largeur).toFloat(), (m.optDouble("y", 0.0) * c.hauteurReelle / c.hauteur).toFloat())
    }

    private fun souris(m: JSONObject) {
        val acces = ServiceAcces.instance ?: return
        val p = point(m)
        val bouton = m.optString("bouton", "gauche")
        when (m.optString("action")) {
            "bas" -> if (bouton == "gauche") { trace.clear(); trace.add(p); debutGeste = SystemClock.elapsedRealtime() }
                     else if (bouton == "droit") acces.geste(listOf(p), 700)          // clic droit = appui long
            "deplacer" -> if (trace.isNotEmpty() && trace.size < 500) trace.add(p)
            "haut" -> if (bouton == "gauche" && trace.isNotEmpty()) {
                trace.add(p)
                acces.geste(ArrayList(trace), (SystemClock.elapsedRealtime() - debutGeste).coerceIn(40, 3000))
                trace.clear()
            }
            "molette" -> {
                // Molette = balayage vertical de l'endroit pointé
                val sens = if (m.optInt("delta") > 0) 1 else -1
                val hauteur = (capture?.hauteurReelle ?: 1000) * 0.3f
                acces.geste(listOf(p, Pair(p.first, p.second + sens * hauteur)), 250)
            }
        }
    }

    private fun clavier(m: JSONObject) {
        if (m.optString("action") != "bas") return
        val acces = ServiceAcces.instance ?: return
        val touche = m.optString("touche")
        when (m.optString("code").ifEmpty { touche }) {
            "Backspace" -> acces.saisir("", 1)
            "Enter", "NumpadEnter" -> acces.entree()
            "Escape" -> acces.action("retour")
            else -> if (touche.length == 1) acces.saisir(touche)
        }
    }

    private fun coller(texte: String) = principal.post {
        try { getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("Support SAWALI", texte)) } catch (e: Exception) { }
        ServiceAcces.instance?.saisir(texte.take(5000))
    }

    private fun notification(texte: String): Notification {
        val arret = PendingIntent.getService(this, 3, Intent(this, ServiceSeance::class.java).setAction(ARRETER), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, ServiceVeille.CANAL_SEANCE).setSmallIcon(R.drawable.notif).setContentTitle("Assistance à distance en cours")
            .setContentText(texte).setOngoing(true).setUsesChronometer(true).setContentIntent(ServiceVeille.ouvrirApplication(this))
            .addAction(Notification.Action.Builder(null, "Arrêter", arret).build()).build()
    }

    private fun annoncer(s: String) = principal.post { Toast.makeText(applicationContext, s, Toast.LENGTH_LONG).show() }

    private fun terminer(motif: String, prevenir: Boolean) {
        if (terminee) return
        terminee = true
        if (prevenir) ws?.send(JSONObject().put("type", "arreter").toString())
        ws?.close(1000, null); ws = null
        mesures?.shutdownNow(); mesures = null
        direct?.fermer(); direct = null
        fichiers?.fermer(); fichiers = null
        capture?.arreter(); capture = null
        ServiceAcces.instance?.let { it.surFocus = null; it.masquerBandeau() }
        projection?.stop(); projection = null
        veille?.let { if (it.isHeld) it.release() }; veille = null
        trace.clear()
        courante = null
        Reponse.effacer(this)
        Discussion.vider()   // rien n'est gardé d'une séance à l'autre
        active = false
        annoncer("Séance d'assistance terminée ($motif)")
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        terminer("application arrêtée", prevenir = true)
        super.onDestroy()
    }

    /** Réponse de la personne, tapée dans la notification. */
    fun repondre(texte: String) {
        Discussion.ajouter(true, texte.take(500))
        envoyer(JSONObject().put("type", "message").put("texte", texte.take(500)))
    }

    companion object {
        const val ARRETER = "bf.sawali.assistance.ARRETER"
        @Volatile var courante: ServiceSeance? = null
            private set
        @Volatile var active = false
            private set
    }
}
