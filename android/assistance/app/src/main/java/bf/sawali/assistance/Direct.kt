package bf.sawali.assistance

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.webrtc.DataChannel
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import java.nio.ByteBuffer
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException

/**
 * Liaison directe (WebRTC) avec la console, pour les FICHIERS seulement : leurs octets ne traversent plus SAWALI.
 * L'offre arrive par le relais ; la réponse repart par le relais. En cas d'échec, rien ne change : le relais reste utilisé.
 */
class Direct(
    private val contexte: Context,
    private val ice: JSONArray?,
    private val repondre: (String) -> Unit,
    private val surTexte: (String) -> Unit,
    private val surBinaire: (ByteArray) -> Unit,
) {
    private val principal = Handler(Looper.getMainLooper())
    private var fabrique: PeerConnectionFactory? = null
    private var pc: PeerConnection? = null
    @Volatile private var canal: DataChannel? = null
    @Volatile private var ferme = false
    private var repondu = false
    private val verrou = Any()                                       // aucun envoi pendant ou après la fermeture
    private val traitement = Executors.newSingleThreadExecutor()     // les données reçues sont traitées dans l'ordre, hors des fils de WebRTC

    val ouverte: Boolean get() = !ferme && canal?.state() == DataChannel.State.OPEN
    fun enAttente(): Long = synchronized(verrou) { if (ferme) 0L else canal?.bufferedAmount() ?: 0L }

    fun texte(s: String) { envoyer(s.toByteArray(Charsets.UTF_8), binaire = false) }

    /** Une trame de fichier trop grosse est découpée (même en-tête répété) : voir Logique.decouperTrame. */
    fun binaire(trame: ByteArray) { Logique.decouperTrame(trame).forEach { envoyer(it, binaire = true) } }

    private fun envoyer(octets: ByteArray, binaire: Boolean) = synchronized(verrou) {
        val c = canal ?: return
        if (!ferme && c.state() == DataChannel.State.OPEN) c.send(DataChannel.Buffer(ByteBuffer.wrap(octets), binaire))
    }

    /** Accepte l'offre de la console. Toute erreur (bibliothèque absente comprise) laisse simplement le relais en place. */
    fun accepter(offre: String) {
        try {
            PeerConnectionFactory.initialize(PeerConnectionFactory.InitializationOptions.builder(contexte.applicationContext).createInitializationOptions())
            val f = PeerConnectionFactory.builder().createPeerConnectionFactory()
            fabrique = f
            val serveurs = ArrayList<PeerConnection.IceServer>()
            for (i in 0 until (ice?.length() ?: 0)) {
                val s = ice!!.getJSONObject(i)
                val b = PeerConnection.IceServer.builder(s.getString("urls"))
                if (s.has("username")) b.setUsername(s.getString("username")).setPassword(s.optString("credential"))
                serveurs.add(b.createIceServer())
            }
            val p = f.createPeerConnection(PeerConnection.RTCConfiguration(serveurs), Observateur()) ?: return
            pc = p
            p.setRemoteDescription(object : Suite() {
                override fun onSetSuccess() {
                    p.createAnswer(object : Suite() {
                        override fun onCreateSuccess(d: SessionDescription) {
                            p.setLocalDescription(Suite(), d)
                            principal.postDelayed({ envoyerReponse() }, 3000)   // adresses pas toutes trouvées : on répond quand même
                        }
                    }, MediaConstraints())
                }
            }, SessionDescription(SessionDescription.Type.OFFER, offre))
        } catch (e: Throwable) { fermer() }
    }

    private fun envoyerReponse() {
        if (ferme || repondu) return
        val sdp = pc?.localDescription?.description ?: return
        repondu = true
        repondre(sdp)
    }

    /** À appeler sur le fil principal (fin de séance ou nouvelle offre). */
    fun fermer() {
        synchronized(verrou) {
            if (ferme) return
            ferme = true
        }
        traitement.shutdown()
        principal.removeCallbacksAndMessages(null)
        try { canal?.unregisterObserver(); canal?.close() } catch (e: Throwable) { }
        canal = null
        try { pc?.dispose() } catch (e: Throwable) { }
        pc = null
        try { fabrique?.dispose() } catch (e: Throwable) { }
        fabrique = null
    }

    private open class Suite : SdpObserver {
        override fun onCreateSuccess(d: SessionDescription) {}
        override fun onSetSuccess() {}
        override fun onCreateFailure(motif: String?) {}
        override fun onSetFailure(motif: String?) {}
    }

    private inner class Observateur : PeerConnection.Observer {
        override fun onDataChannel(c: DataChannel) {
            canal = c
            c.registerObserver(object : DataChannel.Observer {
                override fun onBufferedAmountChange(avant: Long) {}
                override fun onStateChange() {}
                override fun onMessage(tampon: DataChannel.Buffer) {
                    val octets = ByteArray(tampon.data.remaining()).also { tampon.data.get(it) }
                    val binaire = tampon.binary
                    try {
                        traitement.execute { try { if (binaire) surBinaire(octets) else surTexte(String(octets, Charsets.UTF_8)) } catch (e: Exception) { } }
                    } catch (e: RejectedExecutionException) { }   // séance en cours de fermeture
                }
            })
        }
        override fun onIceGatheringChange(etat: PeerConnection.IceGatheringState) {
            if (etat == PeerConnection.IceGatheringState.COMPLETE) principal.post { envoyerReponse() }
        }
        override fun onSignalingChange(etat: PeerConnection.SignalingState) {}
        override fun onIceConnectionChange(etat: PeerConnection.IceConnectionState) {}
        override fun onIceConnectionReceivingChange(recoit: Boolean) {}
        override fun onIceCandidate(candidat: IceCandidate) {}
        override fun onIceCandidatesRemoved(candidats: Array<out IceCandidate>) {}
        override fun onAddStream(flux: MediaStream) {}
        override fun onRemoveStream(flux: MediaStream) {}
        override fun onRenegotiationNeeded() {}
    }
}
