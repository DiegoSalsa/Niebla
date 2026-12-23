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
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject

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
        if (!isChangingConfigurations) model.disconnect()
        super.onStop()
    }
}

class RemoteModel : ViewModel() {
    val identity = LinkIdentity()
    private var job: Job? = null
    private var client: LinkClient? = null
    private val events = RemoteInputQueue()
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
        private set
    var controlEnabled by mutableStateOf(false)
        private set
    var quality by mutableIntStateOf(1)
        private set
    var textDraft by mutableStateOf("")
    var sendingText by mutableStateOf(false)
        private set

    fun event(kind: String, a: Any, b: Any) {
        if (!active || !controlEnabled) return
        if (!events.add(RemoteInputEvent(kind, a, b))) disconnect()
    }

    fun selectMonitor(index: Int) {
        if (sendingText || index == monitor || index !in 0 until monitors) return
        events.clear()
        frame = null
        monitor = index
    }

    fun sendText() {
        if (!active || !controlEnabled || textDraft.isEmpty()) return
        events.addText(textDraft)
        textDraft = ""
        sendingText = true
    }

    fun cancelText() {
        events.cancelText()
    }

    fun connect(host: String, port: String, code: String, control: Boolean, audio: Boolean, relay: Relay?, relayOnly: Boolean) {
        if (running) return
        val connected = try {
            LinkClient(identity, host.trim(), port.toInt(), code.trim().uppercase(), relay, relayOnly)
        } catch (failure: Exception) {
            status = failure.message ?: "Dirección inválida"
            return
        }
        client = connected
        job = viewModelScope.launch {
            running = true
            controlEnabled = control
            status = "Conectando…"
            monitor = 0
            monitors = 0
            quality = 1
            events.clear()
            sendingText = false
            var pendingInput = 0
            var inputFeedback = false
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
                    // With newer hosts, respect the observed backlog. Older hosts
                    // still receive the same conservative text chunks.
                    val capacity = (256 - pendingInput).coerceIn(0, 128)
                    for (event in events.drain(maxEvents = capacity, maxTextEvents = if (inputFeedback) 24 else 16)) {
                        batch.put(JSONArray().put(event.kind).put(event.a).put(event.b))
                    }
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
                    inputFeedback = result.has("pendingInput")
                    pendingInput = result.optInt("pendingInput", 0).coerceIn(0, 256)
                    sendingText = events.hasText || (sendingText && pendingInput > 0)
                    active = current == "active"
                    status = when {
                        !active -> "Autoriza la sesión en Wayland"
                        connected.usingRelay -> "Internet · conexión cifrada"
                        else -> "Conexión cifrada · Niebla Link"
                    }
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
                    connected.close()
                }
                running = false
                active = false
                controlEnabled = false
                frame = null
                events.clear()
                sendingText = false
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
    val preferences = remember {
        context.getSharedPreferences("connection", Context.MODE_PRIVATE).also { saved ->
            // Optional private pairing profile delivered only in a personal APK.
            runCatching {
                val profile = JSONObject(context.assets.open("remote-profile.json").bufferedReader().use { it.readText() })
                val id = profile.getString("id")
                if (saved.getString("profileId", "") != id) {
                    Relay(profile.getString("relayHost"), profile.getInt("relayPort"), profile.getString("relayChannel"), "wss")
                    require(profile.getString("code").matches(Regex("[A-Z2-7]{52}")))
                    saved.edit().putString("profileId", id).putString("host", profile.getString("host"))
                        .putString("port", profile.getString("port")).putString("code", profile.getString("code"))
                        .putString("relayHost", profile.getString("relayHost")).putString("relayPort", profile.getString("relayPort"))
                        .putString("relayChannel", profile.getString("relayChannel")).putString("relayMode", "wss").apply()
                }
            }
        }
    }
    var host by rememberSaveable { mutableStateOf(preferences.getString("host", "") ?: "") }
    var code by rememberSaveable { mutableStateOf(preferences.getString("code", "") ?: "") }
    var port by rememberSaveable { mutableStateOf(preferences.getString("port", "42772") ?: "42772") }
    var input by rememberSaveable { mutableStateOf(true) }
    var audio by rememberSaveable { mutableStateOf(false) }
    var pairing by remember { mutableStateOf(false) }
    var relayHost by rememberSaveable { mutableStateOf(preferences.getString("relayHost", "") ?: "") }
    var relayPort by rememberSaveable { mutableStateOf(preferences.getString("relayPort", "4433") ?: "4433") }
    var relayChannel by rememberSaveable { mutableStateOf(preferences.getString("relayChannel", "") ?: "") }
    var relayMode by rememberSaveable { mutableStateOf(preferences.getString("relayMode", "tcp") ?: "tcp") }
    var relayOnly by rememberSaveable { mutableStateOf(preferences.getBoolean("relayOnly", false)) }
    var showRelay by remember { mutableStateOf(false) }
    var formError by remember { mutableStateOf("") }
    var codex by remember { mutableStateOf<LinkClient?>(null) }
    fun relay() = if (relayHost.isBlank()) null else Relay(relayHost.trim(), relayPort.toInt(), relayChannel.trim(), relayMode)
    fun rememberConnection() {
        preferences.edit().putString("host", host).putString("port", port).putString("code", code)
            .putString("relayHost", relayHost).putString("relayPort", relayPort).putString("relayChannel", relayChannel).putString("relayMode", relayMode).putBoolean("relayOnly", relayOnly).apply()
    }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { codex = null }
    if (codex != null) {
        CodexScreen(codex!!, onBack = { codex = null })
        return
    }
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

    if (model.running) {
        RemoteDesktopScreen(model)
        return
    }

    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Image(painterResource(R.drawable.niebla_symbol), "Niebla", Modifier.size(48.dp))
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    Text("Niebla Remote", style = MaterialTheme.typography.headlineSmall)
                    Text("Niebla Link", color = MaterialTheme.colorScheme.primary)
                }
                TextButton(onClick = { pairing = true }) { Text("Mi identidad") }
            }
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
                TextButton(onClick = { showRelay = !showRelay }) {
                    Text(if (relayHost.isBlank()) "Conexión por Internet" else "Conexión por Internet configurada")
                }
                if (showRelay) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Switch(relayMode == "wss", { relayMode = if (it) "wss" else "tcp"; relayPort = if (it) "443" else "4433" })
                        Spacer(Modifier.width(12.dp))
                        Text("Retransmisión WebSocket (Vercel)")
                    }
                    OutlinedTextField(relayHost, { relayHost = it }, label = { Text("Servidor de retransmisión") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(relayPort, { relayPort = it }, label = { Text("Puerto del servidor") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(relayChannel, { relayChannel = it }, label = { Text("Canal de retransmisión") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Switch(relayOnly, { relayOnly = it }, enabled = relayHost.isNotBlank())
                        Spacer(Modifier.width(12.dp))
                        Text("Usar Internet incluso en la red local")
                    }
                }
                Button(onClick = {
                    runCatching { rememberConnection(); model.connect(host, port, code, input, audio, relay(), relayOnly && relayHost.isNotBlank()) }
                        .onFailure { formError = it.message ?: "Opciones inválidas" }
                }, modifier = Modifier.fillMaxWidth()) { Text("Conectar al escritorio") }
                OutlinedButton(onClick = {
                    runCatching {
                        rememberConnection()
                        codex = LinkClient(model.identity, host.trim(), port.toInt(), code.trim().uppercase(), relay(), relayOnly && relayHost.isNotBlank())
                    }.onFailure { formError = it.message ?: "Opciones inválidas" }
                }, modifier = Modifier.fillMaxWidth()) { Text("Abrir sesiones de Codex") }
                if (formError.isNotBlank()) Text(formError, color = MaterialTheme.colorScheme.error)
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
