package org.niebla.remote

import java.io.BufferedInputStream
import java.net.InetSocketAddress
import java.net.Socket
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import org.json.JSONObject

data class Relay(val host: String, val port: Int, val channel: String) {
    init {
        require(host.isNotBlank() && port in 1..65535 && channel.matches(Regex("[0-9a-f]{64}")))
    }
}

class LinkClient(identity: LinkIdentity, private val host: String, private val port: Int, code: String,
                 private val relay: Relay? = null) {
    private val tls = identity.context(code)
    @Volatile private var retryDirectAt = 0L
    init {
        require(host.isNotBlank() && host.none { it.isWhitespace() || it in "/@?#" })
        require(port in 1..65535)
    }

    private fun direct(): SSLSocket {
        val socket = tls.socketFactory.createSocket() as SSLSocket
        try {
            socket.connect(InetSocketAddress(host, port), 2500)
            return socket
        } catch (failure: Exception) {
            socket.close()
            throw failure
        }
    }

    private fun relaySocket(config: Relay): Socket {
        val outer = SSLContext.getInstance("TLSv1.3").apply { init(null, null, null) }
        val socket = outer.socketFactory.createSocket() as SSLSocket
        try {
            socket.connect(InetSocketAddress(config.host, config.port), 5000)
            socket.soTimeout = 5000
            socket.sslParameters = socket.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
            socket.startHandshake()
            socket.outputStream.write("connect ${config.channel}\n".toByteArray(Charsets.US_ASCII))
            socket.outputStream.flush()
            check(line(socket.inputStream) == "OK") { "Retransmisor sin conexión al equipo" }
            return socket
        } catch (failure: Exception) {
            socket.close()
            throw failure
        }
    }

    fun request(action: String, value: JSONObject = JSONObject()): JSONObject {
        val transport = if (relay != null && System.currentTimeMillis() < retryDirectAt) relaySocket(relay)
        else try { direct() } catch (failure: Exception) {
            relay?.let {
                retryDirectAt = System.currentTimeMillis() + 60_000
                relaySocket(it)
            } ?: throw failure
        }
        transport.use {
            val socket = if (transport is SSLSocket && transport.sslParameters.endpointIdentificationAlgorithm != "HTTPS") transport
            else tls.socketFactory.createSocket(transport, host, port, true) as SSLSocket
            socket.use {
                socket.soTimeout = if (action.startsWith("codex/")) 35000 else 6000
                socket.enabledProtocols = arrayOf("TLSv1.3")
                try {
                    socket.startHandshake()
                } catch (failure: Exception) {
                    android.util.Log.e("NieblaRemote", "Mutual TLS handshake failed", failure)
                    throw IllegalStateException("Autenticación TLS: " + (failure.message ?: failure.javaClass.simpleName), failure)
                }
                val body = value.toString().toByteArray(Charsets.UTF_8)
                val headers = "POST /v1/remote/$action HTTP/1.0\r\nHost: $host\r\n" +
                    "Content-Type: application/json\r\nContent-Length: ${body.size}\r\n\r\n"
                socket.outputStream.write(headers.toByteArray(Charsets.US_ASCII))
                socket.outputStream.write(body)
                socket.outputStream.flush()
                val input = BufferedInputStream(socket.inputStream)
                val status = line(input).split(" ").getOrNull(1)?.toIntOrNull() ?: error("Respuesta inválida")
                var length = -1
                repeat(32) {
                    val header = line(input)
                    if (header.isEmpty()) {
                        check(length in 0..3 * 1024 * 1024) { "Longitud inválida" }
                        val bytes = ByteArray(length)
                        var offset = 0
                        while (offset < bytes.size) {
                            val count = input.read(bytes, offset, bytes.size - offset)
                            check(count > 0) { "Respuesta incompleta" }
                            offset += count
                        }
                        val result = JSONObject(bytes.toString(Charsets.UTF_8))
                        check(status == 200) { result.optString("error", "Conexión rechazada ($status)") }
                        return result
                    }
                    if (header.startsWith("Content-Length:", ignoreCase = true)) {
                        length = header.substringAfter(":").trim().toInt()
                    }
                }
                error("Cabeceras inválidas")
            }
        }
    }

    private fun line(input: java.io.InputStream): String {
        val bytes = java.io.ByteArrayOutputStream()
        repeat(4096) {
            val char = input.read()
            check(char >= 0) { "Conexión cerrada" }
            if (char == 10) return bytes.toString("US-ASCII").trimEnd('\r')
            bytes.write(char)
        }
        error("Cabecera demasiado larga")
    }
}
