package io.github.downloadhelper.mobile

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * 百度登录态（BDUSS / STOKEN）的加密存取。
 *
 * 不落明文：值用 Android Keystore 里的 AES-256-GCM 密钥加密，SharedPreferences 里只有
 * Base64(IV + 密文)。密钥不可导出，应用卸载/重置后失效。
 * 不使用 EncryptedSharedPreferences（会引入 Tink 一堆传递依赖，且 API 已废弃）。
 * 任何异常都不把密文/明文吐给调用方日志，只返回空/失败。
 */
object SecurePrefs {
    private const val FILE = "dlhelper_secure"
    private const val KEY_ALIAS = "dlhelper_baidu_login_v1"
    private const val ANDROID_KEYSTORE = "AndroidKeyStore"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val IV_LEN = 12
    private const val TAG_BITS = 128
    const val KEY_BDUSS = "baidu_bduss"
    const val KEY_STOKEN = "baidu_stoken"

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    private fun secretKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        gen.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setRandomizedEncryptionRequired(true)
                .build(),
        )
        return gen.generateKey()
    }

    private fun encrypt(plain: String): String? {
        return try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, secretKey())
            val iv = cipher.iv
            val ct = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
            Base64.encodeToString(iv + ct, Base64.NO_WRAP)
        } catch (t: Throwable) {
            null
        }
    }

    private fun decrypt(stored: String): String? {
        return try {
            val raw = Base64.decode(stored, Base64.NO_WRAP)
            if (raw.size <= IV_LEN) return null
            val iv = raw.copyOfRange(0, IV_LEN)
            val ct = raw.copyOfRange(IV_LEN, raw.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(TAG_BITS, iv))
            String(cipher.doFinal(ct), Charsets.UTF_8)
        } catch (t: Throwable) {
            null
        }
    }

    /** 保存一对凭据（只写密文）；任一步失败返回 false。 */
    fun save(context: Context, bduss: String, stoken: String): Boolean {
        val encB = encrypt(bduss) ?: return false
        val encS = encrypt(stoken) ?: return false
        return try {
            prefs(context).edit()
                .putString(KEY_BDUSS, encB)
                .putString(KEY_STOKEN, encS)
                .apply()
            true
        } catch (t: Throwable) {
            false
        }
    }

    fun loadBduss(context: Context): String =
        prefs(context).getString(KEY_BDUSS, null)?.let { decrypt(it) }.orEmpty()

    fun loadStoken(context: Context): String =
        prefs(context).getString(KEY_STOKEN, null)?.let { decrypt(it) }.orEmpty()

    fun clear(context: Context) {
        prefs(context).edit().remove(KEY_BDUSS).remove(KEY_STOKEN).apply()
    }

    fun isLoggedIn(context: Context): Boolean =
        loadBduss(context).isNotBlank() && loadStoken(context).isNotBlank()
}