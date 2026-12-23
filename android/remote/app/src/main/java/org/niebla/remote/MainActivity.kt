package org.niebla.remote

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Bundle
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.key.*
import androidx.compose.ui.input.pointer.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import java.util.concurrent.ConcurrentLinkedQueue
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.min

private val palette = darkColorScheme(
    primary = Color(0xFFC9ADEB), onPrimary = Color(0xFF34253D),
    background = Color(0xFF201924), surface = Color(0xFF2C2331),
    onBackground = Color(0xFFF0E6F3), onSurface = Color(0xFFF0E6F3),
    secondary = Color(0xFFBAC7E0), error = Color(0xFFFFB4AB)
)

class MainActivity : ComponentActivity() {
    private val model by viewModels<RemoteModel>()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MaterialTheme(colorScheme = palette) { RemoteScreen(model) } }
    }
    override fun onStop() {
        model.disconnect()
        super.onStop()
    }
}

class RemoteModel : ViewModel() {
    val identity = LinkIdentity()
    private var job: Job? = null
    private var client: LinkClient? = null
    private val events = ConcurrentLinkedQueue<JSONArray>()
    var status by mutableStateOf("")
        private set
    var running by mutableStateOf(false)
        private set
    var active by mutableStateOf(false)
        private set
    var frame by mutableStateOf<Bitmap?>(null)
        private set
    var monitors by mutableIntStateOf(0)
        private set
    var monitor by mutableIntStateOf(0)
    var quality by mutableIntStateOf(1)
        private set

    fun event(kind: String, a: Any, b: Any) {
        if (!active) return
        if (events.size >= 128) {
            disconnect()
            return
        }
        events.add(JSONArray().put(kind).put(a).put(b))
    }

    fun text(value: String) {
        value.codePoints().limit(40).forEach {
            val keysym = if (it <= 255) it else it or 0x01000000
            event("keysym", keysym, true)
            event("keysym", keysym, false)
        }
    }

    fun connect(host: String, port: String, code: String, control: Boolean, audio: Boolean, relay: Relay?) {
        if (running) return
        val connected = try {
            LinkClient(identity, host.trim(), port.toInt(), code.trim().uppercase(), relay)
        } catch (failure: Exception) {
            status = failure.message ?: "Dirección inválida"
            return
        }
        client = connected
        job = viewModelScope.launch {
            running = true
            status = "Conectando…"
            monitor = 0
            monitors = 0
            quality = 1
            events.clear()
            var track: AudioTrack? = null
            var session: String? = null
            var success = 0
            try {
                withContext(Dispatchers.IO) {
                    session = connected.request("start", JSONObject().put("control", control).put("audio", audio)).getString("session")
                    if (audio) {
                        track = AudioTrack.Builder()
                            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
                            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                                .setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
                            .setBufferSizeInBytes(maxOf(19200, AudioTrack.getMinBufferSize(48000,
                                AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT)))
                            .setTransferMode(AudioTrack.MODE_STREAM).build()
                        track?.play()
                    }
                }
                while (isActive) {
                    val batch = JSONArray()
                    repeat(128) { events.poll()?.let { batch.put(it) } }
                    val selected = monitor
                    val profile = quality
                    val started = System.nanoTime()
                    val result = withContext(Dispatchers.IO) {
                        connected.request("poll", JSONObject().put("session", session).put("monitor", selected).put("quality", profile).put("events", batch))
                    }
                    val current = result.optString("status")
                    if (current == "closed") {
                        status = result.optString("error").ifBlank { "Sesión cerrada" }
                        break
                    }
                    active = current == "active"
                    status = if (active) "Conexión cifrada · Niebla Link" else "Autoriza la sesión en Wayland"
                    monitors = result.optJSONArray("monitors")?.length() ?: 0
                    val elapsed = (System.nanoTime() - started) / 1_000_000
                    if (active) {
                        if (elapsed > 300) {
                            quality = maxOf(0, quality - 1)
                            success = 0
                        } else if (elapsed < 100 && ++success >= 40) {
                            quality = minOf(2, quality + 1)
                            success = 0
                        }
                    }
                    val video = result.optString("frame")
                    val pcm = result.optString("audio")
                    if (video.isNotBlank() && monitor == selected) {
                        frame = withContext(Dispatchers.Default) {
                            val bytes = Base64.decode(video, Base64.DEFAULT)
                            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                        }
                    }
                    if (pcm.isNotBlank()) withContext(Dispatchers.IO) {
                        val bytes = Base64.decode(pcm, Base64.DEFAULT)
                        track?.write(bytes, 0, bytes.size, AudioTrack.WRITE_NON_BLOCKING)
                    }
                    delay(if (active) maxOf(10, 65 - elapsed) else 250)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                status = failure.message ?: "Conexión interrumpida"
            } finally {
                withContext(NonCancellable + Dispatchers.IO) {
                    track?.release()
                    if (session != null) runCatching { connected.request("stop", JSONObject().put("session", session)) }
                }
                running = false
                active = false
                frame = null
                events.clear()
                client = null
            }
        }
    }

    fun disconnect() {
        job?.cancel()
        status = "Desconectado"
    }
}

@Composable
private fun RemoteScreen(model: RemoteModel) {
    val context = LocalContext.current
    val preferences = remember { context.getSharedPreferences("connection", Context.MODE_PRIVATE) }
    var host by remember { mutableStateOf(preferences.getString("host", "") ?: "") }
    var code by remember { mutableStateOf(preferences.getString("code", "") ?: "") }
    var port by remember { mutableStateOf(preferences.getString("port", "42772") ?: "42772") }
    var input by remember { mutableStateOf(true) }
    var audio by remember { mutableStateOf(false) }
    var pairing by remember { mutableStateOf(false) }
    var relayHost by remember { mutableStateOf(preferences.getString("relayHost", "") ?: "") }
    var relayPort by remember { mutableStateOf(preferences.getString("relayPort", "4433") ?: "4433") }
    var relayChannel by remember { mutableStateOf(preferences.getString("relayChannel", "") ?: "") }
    var showRelay by remember { mutableStateOf(relayHost.isNotBlank()) }
    var formError by remember { mutableStateOf("") }
    var codex by remember { mutableStateOf<LinkClient?>(null) }
    fun relay() = if (relayHost.isBlank()) null else Relay(relayHost.trim(), relayPort.toInt(), relayChannel.trim())
    fun rememberConnection() {
        preferences.edit().putString("host", host).putString("port", port).putString("code", code)
            .putString("relayHost", relayHost).putString("relayPort", relayPort).putString("relayChannel", relayChannel).apply()
    }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { codex = null }
    if (codex != null) {
        CodexScreen(codex!!, onBack = { codex = null })
        return
    }
    var text by remember { mutableStateOf("") }
    var discovered by remember { mutableStateOf<List<NsdServiceInfo>>(emptyList()) }

    DisposableEffect(Unit) {
        val nsd = context.getSystemService(NsdManager::class.java)
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(type: String) = Unit
            override fun onDiscoveryStopped(type: String) = Unit
            override fun onStartDiscoveryFailed(type: String, error: Int) = Unit
            override fun onStopDiscoveryFailed(type: String, error: Int) = Unit
            override fun onServiceFound(service: NsdServiceInfo) {
                (context as ComponentActivity).runOnUiThread {
                    if (service.serviceName.matches(Regex("[A-Z2-7]{52}")) &&
                        discovered.none { it.serviceName == service.serviceName }) discovered = discovered + service
                }
            }
            override fun onServiceLost(service: NsdServiceInfo) {
                (context as ComponentActivity).runOnUiThread {
                    discovered = discovered.filterNot { it.serviceName == service.serviceName }
                }
            }
        }
        runCatching { nsd.discoverServices("_niebla-link._tcp.", NsdManager.PROTOCOL_DNS_SD, listener) }
        onDispose { runCatching { nsd.stopServiceDiscovery(listener) } }
    }

    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Niebla Remote", style = MaterialTheme.typography.headlineSmall)
                    Text("Niebla Link", color = MaterialTheme.colorScheme.primary)
                }
                if (model.running) TextButton(onClick = model::disconnect) { Text("Desconectar") }
                else TextButton(onClick = { pairing = true }) { Text("Mi identidad") }
            }
            if (!model.running) {
                Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("Conectar al escritorio", style = MaterialTheme.typography.titleLarge)
                    for (service in discovered) {
                        OutlinedButton(onClick = {
                            val nsd = context.getSystemService(NsdManager::class.java)
                            nsd.resolveService(service, object : NsdManager.ResolveListener {
                                override fun onResolveFailed(info: NsdServiceInfo, error: Int) = Unit
                                override fun onServiceResolved(info: NsdServiceInfo) {
                                    (context as ComponentActivity).runOnUiThread {
                                        host = info.host.hostAddress.orEmpty()
                                        port = (info.port + 1).toString()
                                    }
                                }
                            })
                        }) { Text("Equipo en LAN · " + service.serviceName.take(12)) }
                    }
                    OutlinedTextField(host, { host = it }, label = { Text("Dirección del equipo") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(port, { port = it }, label = { Text("Puerto TLS") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(code, { code = it }, label = { Text("Código completo del escritorio") }, modifier = Modifier.fillMaxWidth())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Switch(input, { input = it }); Spacer(Modifier.width(12.dp)); Text("Teclado y puntero")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Switch(audio, { audio = it }); Spacer(Modifier.width(12.dp)); Text("Audio del escritorio")
                    }
                    TextButton(onClick = { showRelay = !showRelay }) { Text("Conexión por Internet") }
                    if (showRelay) {
                        OutlinedTextField(relayHost, { relayHost = it }, label = { Text("Servidor de retransmisión") }, modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(relayPort, { relayPort = it }, label = { Text("Puerto del servidor") }, modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(relayChannel, { relayChannel = it }, label = { Text("Canal de retransmisión") }, modifier = Modifier.fillMaxWidth())
                    }
                    Button(onClick = {
                        runCatching { rememberConnection(); model.connect(host, port, code, input, audio, relay()) }
                            .onFailure { formError = it.message ?: "Opciones inválidas" }
                    }, modifier = Modifier.fillMaxWidth()) { Text("Conectar al escritorio") }
                    OutlinedButton(onClick = {
                        runCatching {
                            rememberConnection()
                            codex = LinkClient(model.identity, host.trim(), port.toInt(), code.trim().uppercase(), relay())
                        }.onFailure { formError = it.message ?: "Opciones inválidas" }
                    }, modifier = Modifier.fillMaxWidth()) { Text("Abrir sesiones de Codex") }
                    if (formError.isNotBlank()) Text(formError, color = MaterialTheme.colorScheme.error)
                }
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (index in 0 until model.monitors) FilterChip(
                        selected = index == model.monitor, onClick = { model.monitor = index },
                        label = { Text("Pantalla " + (index + 1)) })
                }
                DesktopView(model, input, Modifier.weight(1f).fillMaxWidth())
                if (input && model.active) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(text, { text = it.take(40) }, label = { Text("Escribir") }, modifier = Modifier.weight(1f))
                        TextButton(onClick = { model.text(text); text = "" }) { Text("Enviar") }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        for ((label, key) in listOf("Esc" to 1, "Tab" to 15, "Enter" to 28, "⌫" to 14)) {
                            OutlinedButton(onClick = {
                                model.event("key", key, true); model.event("key", key, false)
                            }) { Text(label) }
                        }
                    }
                }
            }
            Text(model.status, color = MaterialTheme.colorScheme.secondary)
        }
    }
    if (pairing) {
        AlertDialog(onDismissRequest = { pairing = false }, title = { Text("Identidad del teléfono") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("Comprueba este código en Niebla Settings y añade el certificado público.")
                    Text(model.identity.code, color = MaterialTheme.colorScheme.primary)
                    OutlinedButton(onClick = {
                        context.getSystemService(ClipboardManager::class.java)
                            .setPrimaryClip(ClipData.newPlainText("Niebla Link", model.identity.pem))
                    }) { Text("Copiar certificado") }
                    OutlinedButton(onClick = {
                        context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_TEXT, model.identity.pem)
                        }, "Certificado público"))
                    }) { Text("Compartir certificado") }
                }
            }, confirmButton = { TextButton(onClick = { pairing = false }) { Text("Cerrar") } })
    }
}

@Composable
private fun DesktopView(model: RemoteModel, input: Boolean, modifier: Modifier) {
    val bitmap = model.frame
    val focus = remember { FocusRequester() }
    Box(modifier.background(Color.Black).focusRequester(focus).onPreviewKeyEvent { event ->
        val native = event.nativeKeyEvent
        if (!input || native.scanCode <= 0) false else {
            model.event("key", native.scanCode, event.type == KeyEventType.KeyDown)
            true
        }
    }.focusable().pointerInput(input, bitmap?.width, bitmap?.height) {
        if (!input || bitmap == null) return@pointerInput
        val scale = min(size.width.toFloat() / bitmap.width, size.height.toFloat() / bitmap.height)
        val width = bitmap.width * scale
        val height = bitmap.height * scale
        val left = (size.width - width) / 2
        val top = (size.height - height) / 2
        awaitPointerEventScope {
            var held = false
            var button = 0x110
            try {
                while (true) {
                    val event = awaitPointerEvent()
                    val change = event.changes.firstOrNull() ?: continue
                    val x = (change.position.x - left) / width
                    val y = (change.position.y - top) / height
                    val inside = x in 0f..1f && y in 0f..1f
                    if (inside || held) model.event("absolute", x.coerceIn(0f, 1f).toDouble(), y.coerceIn(0f, 1f).toDouble())
                    if (inside && change.changedToDown()) {
                        focus.requestFocus()
                        button = if (event.buttons.isSecondaryPressed) 0x111 else 0x110
                        model.event("button", button, true)
                        held = true
                    }
                    if (held && change.changedToUp()) {
                        model.event("button", button, false)
                        held = false
                    }
                    if (event.type == PointerEventType.Scroll && inside) {
                        model.event("scroll", change.scrollDelta.x.toDouble(), change.scrollDelta.y.toDouble())
                    }
                    if (inside || held) change.consume()
                }
            } finally {
                if (held) model.event("button", button, false)
            }
        }
    }, contentAlignment = Alignment.Center) {
        if (bitmap != null) Image(bitmap.asImageBitmap(), "Escritorio remoto",
            modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
        else Text("Esperando imagen", color = Color.LightGray)
    }
}
