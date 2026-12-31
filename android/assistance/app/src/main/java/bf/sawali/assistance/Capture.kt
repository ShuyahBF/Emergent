package bf.sawali.assistance

import android.content.Context
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Handler
import android.os.HandlerThread
import android.view.Display
import java.io.ByteArrayOutputStream

/**
 * Image de l'écran : seules les zones modifiées partent, en JPEG. La cadence suit l'activité de l'écran et la liaison
 * (on n'ajoute rien tant que la file d'envoi est pleine).
 */
class Capture(
    context: Context, private val projection: MediaProjection,
    private val envoyer: (ByteArray) -> Unit, private val fileAttente: () -> Long,
    private val surTaille: (Int, Int) -> Unit,
) {
    private val ecran: Display = context.getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
    private val densite = context.resources.displayMetrics.densityDpi
    private val fil = HandlerThread("capture").apply { start() }
    private val h = Handler(fil.looper)
    private var lecteur: ImageReader? = null
    private var virtuel: VirtualDisplay? = null
    private var pixels: IntArray? = null
    private var tampon: Bitmap? = null
    @Volatile var qualite = 60
    @Volatile var echelle = 100
    @Volatile private var complet = true
    @Volatile var largeurReelle = 1
        private set
    @Volatile var hauteurReelle = 1
        private set
    @Volatile var largeur = 2
        private set
    @Volatile var hauteur = 2
        private set
    private var attente = 100L
    @Volatile private var arretee = false

    private val boucle = object : Runnable {
        override fun run() {
            if (arretee) return
            try { tour() } catch (e: Exception) { attente = 500 }
            h.postDelayed(this, attente)
        }
    }

    fun demarrer() { h.post(boucle) }

    fun imageComplete() { complet = true }

    /** Recrée le lecteur d'images si l'écran a tourné ou si l'échelle a changé. */
    private fun ajuster() {
        val p = Point()
        @Suppress("DEPRECATION") ecran.getRealSize(p)
        val (l, ht) = Logique.tailleCapture(p.x, p.y, echelle)
        largeurReelle = p.x; hauteurReelle = p.y
        if (lecteur != null && l == largeur && ht == hauteur) return
        largeur = l; hauteur = ht
        val nouveau = ImageReader.newInstance(l, ht, PixelFormat.RGBA_8888, 2)
        val v = virtuel
        // Un seul affichage virtuel par accord (Android 14) : on le redimensionne
        if (v == null) virtuel = projection.createVirtualDisplay("assistance", l, ht, densite,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, nouveau.surface, null, h)
        else { v.resize(l, ht, densite); v.surface = nouveau.surface }
        lecteur?.close()
        lecteur = nouveau
        pixels = null
        tampon = null
        complet = true
        surTaille(l, ht)
    }

    private fun tour() {
        ajuster()
        if (fileAttente() > 1_500_000) { attente = 200; return }
        var actuels: IntArray? = null
        lecteur?.acquireLatestImage()?.use { image ->
            val plan = image.planes[0]
            val pleine = plan.rowStride / plan.pixelStride
            val b = tampon?.takeIf { it.width == pleine && it.height == image.height }
                ?: Bitmap.createBitmap(pleine, image.height, Bitmap.Config.ARGB_8888).also { tampon = it }
            plan.buffer.rewind()
            b.copyPixelsFromBuffer(plan.buffer)
            val px = IntArray(largeur * hauteur)
            b.getPixels(px, 0, largeur, 0, 0, largeur, hauteur)
            actuels = px
        }
        val forcer = complet
        // Écran immobile : Android ne fournit pas d'image ; on renvoie la dernière si une image complète est demandée
        val px = actuels ?: if (forcer) pixels else null
        if (px == null) { attente = minOf(400, attente + 50); return }
        complet = false
        val zones = Logique.zonesModifiees(if (forcer) null else pixels, px, largeur, hauteur)
        pixels = px
        if (zones.isEmpty()) { attente = minOf(400, attente + 50); return }
        val image = Bitmap.createBitmap(px, largeur, hauteur, Bitmap.Config.ARGB_8888)
        for (z in zones) {
            val morceau = Bitmap.createBitmap(image, z.x, z.y, z.largeur, z.hauteur)
            val flux = ByteArrayOutputStream()
            morceau.compress(Bitmap.CompressFormat.JPEG, qualite.coerceIn(20, 95), flux)
            envoyer(Logique.trameTuile(z, flux.toByteArray()))
            if (morceau !== image) morceau.recycle()
        }
        image.recycle()
        attente = 90
    }

    fun arreter() {
        arretee = true
        h.post {
            virtuel?.release(); virtuel = null
            lecteur?.close(); lecteur = null
            fil.quitSafely()
        }
    }
}
