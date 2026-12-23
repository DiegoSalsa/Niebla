package org.niebla.remote

import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.SecureRandom
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.RequestBody.Companion.toRequestBody
import okio.ByteString
import okio.ByteString.Companion.toByteString

/** The outer WebSocket carries the encrypted bytes of a normal Link TLS socket. */
internal class WebSocketTunnel private constructor(
    val socket: Socket,
    private val wire: Socket,
) : AutoCloseable {
    private val closed = AtomicBoolean(false)
    private val ready = CountDownLatch(1)
    private lateinit var websocket: WebSocket
    private var error: String? = null

    val isClosed get() = closed.get()

    private val listener = object : WebSocketListener() {
        override fun onMessage(webSocket: WebSocket, text: String) {
            if (text == "OK") ready.countDown()
            else fail("Respuesta de retransmisión inválida")
        }

        override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
            try {
                wire.getOutputStream().write(bytes.toByteArray())
            } catch (_: IOException) { close() }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            fail("El retransmisor cerró la conexión")
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            fail(response?.let { "Retransmisor HTTP ${it.code}" } ?: "Retransmisor no disponible")
        }
    }

    private fun fail(message: String) {
        error = message
        close()
    }

    private fun launch(config: Relay) {
        val id = ByteArray(16).also { SecureRandom().nextBytes(it) }.toByteString().hex()
        val base = "https://${config.host}:${config.port}/api/relay"
        val request = Request.Builder().url(base)
            .header("Authorization", "Bearer ${config.channel}")
            .header("X-Niebla-Session", id)
        client.newCall(request.post(ByteArray(0).toRequestBody()).build()).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Retransmisor HTTP ${response.code}")
        }
        websocket = client.newWebSocket(request.url(base.replaceFirst("https:", "wss:"))
            .header("X-Niebla-Role", "connect").get().build(), listener)
        if (!ready.await(24, TimeUnit.SECONDS) || closed.get()) {
            throw IOException(error ?: "El PC no respondió por Internet")
        }
        Thread({
            try {
                val bytes = ByteArray(65536)
                val source = wire.getInputStream()
                while (!closed.get()) {
                    val count = source.read(bytes)
                    if (count < 0) break
                    if (websocket.queueSize() > 4 * 1024 * 1024 ||
                        !websocket.send(bytes.toByteString(0, count))) break
                }
            } catch (_: IOException) {
            } finally { close() }
        }, "niebla-wss-send").apply { isDaemon = true }.start()
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        ready.countDown()
        if (::websocket.isInitialized) websocket.cancel()
        runCatching { wire.close() }
        runCatching { socket.close() }
    }

    companion object {
        private val client = OkHttpClient.Builder()
            .followRedirects(false).followSslRedirects(false)
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(8, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS)
            .build()

        fun open(config: Relay): WebSocketTunnel {
            val loopback = InetAddress.getLoopbackAddress()
            val tunnel = ServerSocket(0, 1, loopback).use { listener ->
                val local = Socket(loopback, listener.localPort)
                try { WebSocketTunnel(local, listener.accept()) }
                catch (failure: Exception) { local.close(); throw failure }
            }
            try {
                tunnel.launch(config)
                return tunnel
            } catch (failure: Exception) {
                tunnel.close()
                throw failure
            }
        }
    }
}
