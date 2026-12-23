package org.niebla.remote

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject

@Composable
fun CodexScreen(client: LinkClient, onBack: () -> Unit) {
    var sessions by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var cursor by remember { mutableStateOf("") }
    var selected by remember { mutableStateOf("") }
    var title by remember { mutableStateOf("") }
    var history by remember { mutableStateOf("") }
    var progress by remember { mutableStateOf("") }
    var diff by remember { mutableStateOf("") }
    var pending by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var input by remember { mutableStateOf("") }
    var resumed by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    suspend fun request(action: String, data: JSONObject = JSONObject()) =
        withContext(Dispatchers.IO) { client.request("codex/$action", data) }

    fun action(block: suspend () -> Unit) {
        if (busy) return
        scope.launch {
            busy = true
            error = ""
            try { block() } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.message ?: "No se pudo contactar a Codex"
            } finally { busy = false }
        }
    }

    fun list(more: Boolean = false) = action {
        val result = request("list", if (more) JSONObject().put("cursor", cursor) else JSONObject())
        sessions = (if (more) sessions else emptyList()) + objects(result.optJSONArray("data"))
        cursor = if (result.isNull("nextCursor")) "" else result.optString("nextCursor")
    }

    LaunchedEffect(client) {
        list()
        try {
            while (isActive) {
                delay(1000)
                if (busy || selected.isEmpty()) continue
                try {
                    val state = request("poll")
                    pending = objects(state.optJSONArray("approvals"))
                    for (event in objects(state.optJSONArray("events"))) {
                        val params = event.optJSONObject("params") ?: continue
                        if (params.optString("threadId").let { it.isNotEmpty() && it != selected }) continue
                        when (event.optString("method")) {
                            "item/agentMessage/delta" -> progress = (progress + params.optString("delta")).takeLast(40000)
                            "turn/diff/updated" -> diff = params.optString("diff")
                            "turn/plan/updated" -> progress = (progress + "\n" + params.optJSONArray("plan")?.toString().orEmpty()).takeLast(40000)
                            "turn/completed" -> progress = (progress + "\nTurno: " + params.optJSONObject("turn")?.optString("status")).takeLast(40000)
                        }
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (failure: Exception) {
                    error = failure.message.orEmpty()
                }
            }
        } finally {
            withContext(NonCancellable + Dispatchers.IO) { runCatching { client.request("codex/disconnect") }; client.close() }
        }
    }

    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row {
                Text("Codex", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
                TextButton(onClick = onBack) { Text("Volver") }
            }
            if (selected.isEmpty()) {
                Text("Sesiones · Niebla Link", color = MaterialTheme.colorScheme.primary)
                Button(onClick = { list() }, enabled = !busy) { Text("Actualizar") }
                Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (session in sessions) Card(onClick = {
                        action {
                            val id = session.getString("id")
                            val result = request("read", JSONObject().put("thread", id))
                            title = session.optString("name").takeUnless { it.isBlank() || it == "null" }
                                ?: session.optString("preview", id)
                            selected = id
                            history = renderHistory(result.optJSONObject("history")?.optJSONArray("data"))
                            resumed = false
                            progress = ""; diff = ""
                        }
                    }, enabled = !busy) {
                        Column(Modifier.fillMaxWidth().padding(14.dp)) {
                            Text(session.optString("name").takeUnless { it.isBlank() || it == "null" }
                                ?: session.optString("preview", session.optString("id")), style = MaterialTheme.typography.titleMedium)
                            Text(session.optString("cwd"), style = MaterialTheme.typography.bodySmall)
                            Text(session.optJSONObject("status")?.optString("type").orEmpty())
                        }
                    }
                    if (cursor.isNotEmpty()) TextButton(onClick = { list(true) }, enabled = !busy) { Text("Más sesiones") }
                }
            } else {
                Row {
                    Text(title, style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                    TextButton(onClick = { selected = ""; resumed = false; list() }, enabled = !busy) { Text("Sesiones") }
                }
                Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (history.isNotBlank()) Text(history)
                    if (progress.isNotBlank()) Text(progress)
                    if (diff.isNotBlank()) {
                        Text("Cambios", style = MaterialTheme.typography.titleMedium)
                        Text(diff, style = MaterialTheme.typography.bodySmall)
                    }
                    for (approval in pending) Card {
                        Column(Modifier.padding(12.dp)) {
                            Text("Autorización solicitada", style = MaterialTheme.typography.titleMedium)
                            Text(approval.optJSONObject("params")?.toString(2).orEmpty())
                            approval.optJSONObject("item")?.takeIf { it.length() > 0 }?.let { Text(it.toString(2)) }
                            Row {
                                for ((label, decision) in listOf("Autorizar" to "accept", "Rechazar" to "decline", "Cancelar" to "cancel")) {
                                    TextButton(onClick = {
                                        action {
                                            request("approve", JSONObject().put("id", approval.getString("id")).put("decision", decision))
                                            pending = pending.filterNot { it.optString("id") == approval.optString("id") }
                                        }
                                    }, enabled = !busy) { Text(label) }
                                }
                            }
                        }
                    }
                }
                if (!resumed) Button(onClick = {
                    action {
                        request("resume", JSONObject().put("thread", selected))
                        resumed = true
                    }
                }, enabled = !busy) { Text("Reanudar sesión") }
                else Row {
                    OutlinedTextField(input, { input = it }, label = { Text("Instrucción") }, modifier = Modifier.weight(1f))
                    TextButton(onClick = {
                        action {
                            request("send", JSONObject().put("thread", selected).put("text", input))
                            input = ""
                        }
                    }, enabled = !busy && input.isNotBlank()) { Text("Enviar") }
                }
            }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        }
    }
}

private fun objects(array: JSONArray?): List<JSONObject> =
    if (array == null) emptyList() else (0 until array.length()).mapNotNull { array.optJSONObject(it) }

private fun renderHistory(turns: JSONArray?): String = buildString {
    for (turn in objects(turns).reversed()) {
        for (item in objects(turn.optJSONArray("items"))) {
            when (item.optString("type")) {
                "agentMessage" -> appendLine(item.optString("text"))
                "userMessage" -> for (content in objects(item.optJSONArray("content"))) appendLine("Tú · " + content.optString("text"))
                "fileChange" -> appendLine(item.optJSONArray("changes")?.toString(2).orEmpty())
            }
        }
    }
}
