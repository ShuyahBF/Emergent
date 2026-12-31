package bf.sawali.assistance

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.RemoteInput
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build

/** Message reçu pendant une séance : notification visible avec « Répondre » directement dedans. */
class Reponse : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val texte = RemoteInput.getResultsFromIntent(intent)?.getCharSequence(CLE)?.toString()?.trim().orEmpty()
        if (texte.isNotEmpty()) ServiceSeance.courante?.repondre(texte)
        effacer(context)
    }

    companion object {
        private const val CLE = "reponse"
        private const val NUMERO = 4

        fun afficher(c: Context, de: String, texte: String) {
            val drapeaux = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            val envoi = PendingIntent.getBroadcast(c, NUMERO, Intent(c, Reponse::class.java), drapeaux)
            val saisie = RemoteInput.Builder(CLE).setLabel("Votre réponse").build()
            c.getSystemService(NotificationManager::class.java).notify(NUMERO,
                Notification.Builder(c, ServiceVeille.CANAL_DEMANDE).setSmallIcon(R.drawable.notif)
                    .setContentTitle("Message de $de").setContentText(texte).setStyle(Notification.BigTextStyle().bigText(texte))
                    .addAction(Notification.Action.Builder(null, "Répondre", envoi).addRemoteInput(saisie).build()).build())
        }

        fun effacer(c: Context) = c.getSystemService(NotificationManager::class.java).cancel(NUMERO)
    }
}
