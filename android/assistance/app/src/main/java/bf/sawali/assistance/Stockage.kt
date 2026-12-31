package bf.sawali.assistance

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Ce que l'appareil garde : le jeton de rattachement (chiffré par le coffre Android) et les renseignements de l'abonnement. */
class Stockage(context: Context) {
    private val p = context.applicationContext.getSharedPreferences("assistance", Context.MODE_PRIVATE)

    private fun cle(): SecretKey {
        val coffre = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (coffre.getKey("assistance", null) as? SecretKey)?.let { return it }
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        g.init(KeyGenParameterSpec.Builder("assistance", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        return g.generateKey()
    }

    var jeton: String?
        get() = try {
            p.getString("jeton", null)?.let {
                val brut = Base64.decode(it, Base64.NO_WRAP)
                val c = Cipher.getInstance("AES/GCM/NoPadding")
                c.init(Cipher.DECRYPT_MODE, cle(), GCMParameterSpec(128, brut, 0, 12))
                String(c.doFinal(brut, 12, brut.size - 12))
            }
        } catch (e: Exception) { null }
        set(valeur) {
            if (valeur == null) { p.edit().remove("jeton").apply(); return }
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.ENCRYPT_MODE, cle())
            p.edit().putString("jeton", Base64.encodeToString(c.iv + c.doFinal(valeur.toByteArray()), Base64.NO_WRAP)).apply()
        }

    var abonne: String
        get() = p.getString("abonne", "") ?: ""
        set(v) = p.edit().putString("abonne", v).apply()
    var formule: String
        get() = p.getString("formule", "") ?: ""
        set(v) = p.edit().putString("formule", v).apply()
    var echeance: String
        get() = p.getString("echeance", "") ?: ""
        set(v) = p.edit().putString("echeance", v).apply()
    /** Rester joignable quand l'écran est éteint (processeur et Wi-Fi gardés éveillés) ; activé par défaut. */
    var eveil: Boolean
        get() = p.getBoolean("eveil", true)
        set(v) = p.edit().putBoolean("eveil", v).apply()

    var dossierPartage: String?
        get() = p.getString("dossier_partage", null)
        set(v) = p.edit().putString("dossier_partage", v).apply()

    /** Identifiant ALÉATOIRE de cette installation (aucun identifiant matériel). */
    val empreinte: String
        get() = p.getString("empreinte", null) ?: UUID.randomUUID().toString().replace("-", "").also { p.edit().putString("empreinte", it).apply() }

    fun oublier() {
        jeton = null
        abonne = ""; formule = ""; echeance = ""
    }
}
