package org.niebla.remote

import java.io.BufferedInputStream
import java.io.EOFException
import java.io.IOException
import java.net.InetSocketAddress
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import org.json.JSONArray
import org.json.JSONObject

data class Relay(val host: String, val port: Int, val channel: String, val mode: String = "tcp") {
    init {
        require(host.isNotBlank() && host.none { it.isWhitespace() || it in "/@?#:" } &&
            port in 1..65535 && channel.matches(Regex("[0-9a-f]{64}")) && mode in listOf("tcp", "wss"))
    }
}

class LinkClient(identity: LinkIdentity, private val host: String, private val port: Int, code: String,
                 private val relay: Relay? = null, private val relayOnly: Boolean = false) : AutoCloseable {
    private val tls = identity.context(code)
    private val peerHost = host.ifBlank { "niebla-link" }
    private var retryDirectAt = 0L
    private var tunnel: WebSocketTunnel? = null
    private var tunnelTls: SSLSocket? = null
    private var tunnelInput: BufferedInputStream? = null
    private var lastUse = 0L
    @Volatile var usingRelay = false
        private set

    init {
        require((host.isNotBlank() || relay != null) && host.none { it.isWhitespace() || it in "/@?#" })
        require(port in 1..65535 && (!relayOnly || relay != null))
    }

    private fun handshake(socket: SSLSocket) {
        socket.soTimeout = 6000
        socket.enabledProtocols = arrayOf("TLSv1.3")
        socket.startHandshake()
    }

    private fun direct(): SSLSocket {
        val socket = tls.socketFactory.createSocket() as SSLSocket
        try {
            socket.connect(InetSocketAddress(host, port), 2500)
            handshake(socket)
            return socket
        } catch (failure: Exception) {
            socket.close()
            throw failure
        }
    }

    private fun tcpRelay(config: Relay): SSLSocket {
        val outer = SSLContext.getInstance("TLSv1.3").apply { init(null, null, null) }
        val socket = outer.socketFactory.createSocket() as SSLSocket
        try {
            socket.connect(InetSocketAddress(config.host, config.port), 5000)
            socket.soTimeout = 6000
            socket.sslParameters = socket.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
            socket.startHandshake()
            socket.outputStream.write("connect ${config.channel}\n".toByteArray(Charsets.US_ASCII))
            socket.outputStream.flush()
            check(line(socket.inputStream) == "OK") { "Retransmisor sin conexión al equipo" }
            return (tls.socketFactory.createSocket(socket, peerHost, port, true) as SSLSocket).also(::handshake)
        } catch (failure: Exception) {
            socket.close()
            throw failure
        }
    }

    private fun websocket(config: Relay): Pair<SSLSocket, BufferedInputStream> {
        if (tunnel?.isClosed == true || System.currentTimeMillis() - lastUse > 5000) close()
        if (tunnelTls == null) {
            val opened = WebSocketTunnel.open(config)
            try {
                val secured = tls.socketFactory.createSocket(opened.socket, peerHost, port, true) as SSLSocket
                handshake(secured)
                tunnel = opened
                tunnelTls = secured
                tunnelInput = BufferedInputStream(secured.inputStream)
            } catch (failure: Exception) {
                opened.close()
                throw failure
            }
        }
        return tunnelTls!! to tunnelInput!!
    }

    private fun throughWebSocket(config: Relay, action: String, value: JSONObject): JSONObject {
        try {
            val (socket, input) = websocket(config)
            val result = exchange(socket, input, action, value, persistent = true)
            lastUse = System.currentTimeMillis()
            return result
        } catch (failure: Exception) {
            close()
            throw failure
        }
    }

    @Synchronized
    fun request(action: String, value: JSONObject = JSONObject()): JSONObject {
        if (!relayOnly && host.isNotBlank() && tunnelTls == null && System.currentTimeMillis() >= retryDirectAt) {
            val socket = try { direct() } catch (failure: Exception) {
                if (relay == null) throw failure
                retryDirectAt = System.currentTimeMillis() + 60_000
                null
            }
            if (socket != null) {
                usingRelay = false
                return socket.use {
                    exchange(it, BufferedInputStream(it.inputStream), action, value, persistent = false)
                }
            }
        }
        val config = relay ?: error("El equipo no está disponible")
        usingRelay = true
        if (config.mode == "tcp") return tcpRelay(config).use {
            exchange(it, BufferedInputStream(it.inputStream), action, value, persistent = false)
        }
        try {
            return throughWebSocket(config, action, value)
        } catch (failure: IOException) {
            // A poll can be reissued after a tunnel renewal. Never replay
            // keyboard/button events or a command whose delivery is uncertain.
            if (action != "poll" && action != "codex/poll") throw failure
            val retry = JSONObject(value.toString())
            if (action == "poll") retry.put("events", JSONArray())
            return throughWebSocket(config, action, retry)
        }
    }

    @Synchronized
    override fun close() {
        tunnel?.close()
        runCatching { tunnelTls?.close() }
        tunnel = null
        tunnelTls = null
        tunnelInput = null
        lastUse = 0
    }

    private fun exchange(socket: SSLSocket, input: BufferedInputStream, action: String, value: JSONObject,
                         persistent: Boolean): JSONObject {
        socket.soTimeout = if (action.startsWith("codex/")) 35000 else 8000
        val body = value.toString().toByteArray(Charsets.UTF_8)
        val version = if (persistent) "1.1" else "1.0"
        val headers = "POST /v1/remote/$action HTTP/$version\r\nHost: $peerHost\r\n" +
            "Content-Type: application/json\r\nContent-Length: ${body.size}\r\n\r\n"
        socket.outputStream.write(headers.toByteArray(Charsets.US_ASCII))
        socket.outputStream.write(body)
        socket.outputStream.flush()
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
                    if (count <= 0) throw EOFException("Respuesta incompleta")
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

    private fun line(input: java.io.InputStream): String {
        val bytes = java.io.ByteArrayOutputStream()
        repeat(4096) {
            val char = input.read()
            if (char < 0) throw EOFException("Conexión cerrada")
            if (char == 10) return bytes.toString("US-ASCII").trimEnd('\r')
            bytes.write(char)
        }
        error("Cabecera demasiado larga")
    }
}
