package org.niebla.remote

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.math.BigInteger
import java.net.Socket
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.Principal
import java.security.PrivateKey
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.util.Date
import javax.net.ssl.SSLContext
import javax.net.ssl.X509KeyManager
import javax.net.ssl.X509TrustManager
import javax.security.auth.x500.X500Principal

class LinkIdentity {
    private val alias = "niebla-link-mobile"
    private val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    init {
        if (!store.containsAlias(alias)) {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                initialize(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY)
                    .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                    .setDigests(KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                    .setCertificateSubject(X500Principal("CN=Niebla Remote"))
                    .setCertificateSerialNumber(BigInteger.ONE)
                    .setCertificateNotBefore(Date(System.currentTimeMillis() - 86_400_000))
                    .setCertificateNotAfter(Date(System.currentTimeMillis() + 315_360_000_000L))
                    .build())
                generateKeyPair()
            }
        }
    }

    private val certificate get() = store.getCertificate(alias) as X509Certificate
    val code get() = fingerprint(certificate)
    val pem get() = "-----BEGIN CERTIFICATE-----\n" +
        Base64.encodeToString(certificate.encoded, Base64.DEFAULT).trimEnd() +
        "\n-----END CERTIFICATE-----\n"

    fun context(expected: String): SSLContext {
        require(expected.matches(Regex("[A-Z2-7]{52}"))) { "Código del escritorio inválido" }
        val client = object : X509KeyManager {
            override fun getClientAliases(keyType: String?, issuers: Array<out Principal>?) =
                if (keyType?.startsWith("EC") == true) arrayOf(alias) else null
            override fun chooseClientAlias(keyType: Array<out String>?, issuers: Array<out Principal>?, socket: Socket?) =
                if (keyType?.any { it.startsWith("EC") } == true) alias else null
            override fun getServerAliases(keyType: String?, issuers: Array<out Principal>?) = null
            override fun chooseServerAlias(keyType: String?, issuers: Array<out Principal>?, socket: Socket?) = null
            override fun getCertificateChain(alias: String?) = if (alias == this@LinkIdentity.alias) arrayOf(certificate) else null
            override fun getPrivateKey(alias: String?): PrivateKey? =
                if (alias == this@LinkIdentity.alias) store.getKey(alias, null) as PrivateKey else null
        }
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                throw CertificateException("Cliente TLS inesperado")
            }
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                val peer = chain?.firstOrNull() ?: throw CertificateException("Certificado ausente")
                peer.checkValidity()
                if (fingerprint(peer) != expected) throw CertificateException("El código no coincide con el certificado")
            }
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        return SSLContext.getInstance("TLSv1.3").apply { init(arrayOf(client), arrayOf(trust), null) }
    }

    companion object {
        fun fingerprint(certificate: X509Certificate): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
            val alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
            var buffer = 0
            var bits = 0
            return buildString {
                for (byte in digest) {
                    buffer = (buffer shl 8) or (byte.toInt() and 255)
                    bits += 8
                    while (bits >= 5) {
                        bits -= 5
                        append(alphabet[(buffer shr bits) and 31])
                    }
                }
                if (bits > 0) append(alphabet[(buffer shl (5 - bits)) and 31])
            }
        }
    }
}
