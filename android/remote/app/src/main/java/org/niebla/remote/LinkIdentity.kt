package org.niebla.remote

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.util.Date
import javax.net.ssl.SSLContext
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.X509TrustManager
import javax.security.auth.x500.X500Principal

class LinkIdentity {
    private val alias = "niebla-link-mobile-tls"
    private val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    init {
        if (!store.containsAlias(alias)) {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                initialize(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY)
                    .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                    // Conscrypt signs the pre-hashed TLS transcript through NONEwithECDSA.
                    .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256,
                        KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                    .setCertificateSubject(X500Principal("CN=Niebla Remote"))
                    .setCertificateSerialNumber(BigInteger.ONE)
                    .setCertificateNotBefore(Date(System.currentTimeMillis() - 86_400_000))
                    .setCertificateNotAfter(Date(System.currentTimeMillis() + 315_360_000_000L))
                    .build())
                generateKeyPair()
            }
        }
        // The development identity omitted DIGEST_NONE and cannot sign TLS handshakes.
        if (store.containsAlias("niebla-link-mobile")) store.deleteEntry("niebla-link-mobile")
    }

    private val certificate get() = store.getCertificate(alias) as X509Certificate
    val code get() = fingerprint(certificate)
    val pem get() = "-----BEGIN CERTIFICATE-----\n" +
        Base64.encodeToString(certificate.encoded, Base64.DEFAULT).trimEnd() +
        "\n-----END CERTIFICATE-----\n"

    fun context(expected: String): SSLContext {
        require(expected.matches(Regex("[A-Z2-7]{52}"))) { "Código del escritorio inválido" }
        val managers = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply {
            init(store, null)
        }.keyManagers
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
        return SSLContext.getInstance("TLS").apply { init(managers, arrayOf(trust), null) }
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
