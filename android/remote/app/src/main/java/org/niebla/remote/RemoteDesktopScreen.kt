package org.niebla.remote

import android.content.res.Configuration
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.key.*
import androidx.compose.ui.input.pointer.*
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

private const val LEFT = 0x110
private const val RIGHT = 0x111

private enum class PointerMode { Trackpad, Direct }
private enum class MultiGesture { Undecided, Scroll, Zoom }

private class PointerControls(private val model: RemoteModel) {
    var cursor by mutableStateOf(screenCenter)
        private set
    var zoom by mutableFloatStateOf(MIN_ZOOM)
        private set
    var center by mutableStateOf(screenCenter)
        private set
    var dragging by mutableStateOf(false)
        private set
    var positioned by mutableStateOf(false)
        private set

    private var area: Size = Size.Zero
    var aspect: Float = 16f / 9f

    fun viewport(size: Size = area): RemoteViewport? =
        if (size.width > 0 && size.height > 0) RemoteViewport(size, aspect, zoom, center) else null

    fun resize(size: Size) { area = size }

    fun move(point: Offset, keepVisible: Boolean) {
        cursor = point.onScreen()
        positioned = true
        model.event("absolute", cursor.x.toDouble(), cursor.y.toDouble())
        if (keepVisible && zoom > MIN_ZOOM) viewport()?.let { center = it.follow(cursor) }
    }

    fun click(button: Int = LEFT) {
        if (dragging) {
            finishDrag()
            return
        }
        move(cursor, keepVisible = true)
        model.event("button", button, true)
        model.event("button", button, false)
    }

    fun toggleDrag() {
        if (dragging) finishDrag()
        else {
            move(cursor, keepVisible = true)
            dragging = true
            model.event("button", LEFT, true)
        }
    }

    fun finishDrag() {
        if (dragging) model.event("button", LEFT, false)
        dragging = false
    }

    fun scale(factor: Float, previousAnchor: Offset? = null, newAnchor: Offset? = null) {
        val before = viewport() ?: return
        val anchor = previousAnchor ?: if (positioned) before.toView(cursor) else Offset(area.width / 2, area.height / 2)
        val next = (zoom * factor).coerceIn(MIN_ZOOM, MAX_ZOOM)
        val after = RemoteViewport(area, aspect, next, center)
        center = before.centerForZoom(after, anchor, newAnchor ?: anchor)
        zoom = next
    }

    fun resetZoom() {
        zoom = MIN_ZOOM
        center = screenCenter
    }

    fun scroll(delta: Offset) {
        model.event("scroll", delta.x.toDouble().coerceIn(-4096.0, 4096.0),
            delta.y.toDouble().coerceIn(-4096.0, 4096.0))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun RemoteDesktopScreen(model: RemoteModel) {
    var mode by rememberSaveable { mutableStateOf(PointerMode.Trackpad) }
    var keyboardVisible by rememberSaveable { mutableStateOf(false) }
    var monitorMenu by remember { mutableStateOf(false) }
    val controls = remember(model.monitor) { PointerControls(model) }
    val hasFrame by remember { derivedStateOf { model.frame != null } }
    val enabled = model.active && model.controlEnabled && hasFrame
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    val softwareKeyboard = LocalSoftwareKeyboardController.current
    val keyboardFocus = remember { FocusRequester() }

    DisposableEffect(controls) {
        onDispose { controls.finishDrag() }
    }
    LaunchedEffect(enabled) {
        if (!enabled) controls.finishDrag()
    }

    Surface(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).imePadding().padding(8.dp)) {
            Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    androidx.compose.foundation.Image(painterResource(R.drawable.niebla_symbol), "Niebla",
                        Modifier.size(36.dp))
                    Column(Modifier.weight(1f).padding(start = 6.dp)) {
                        Text("Niebla Remote", style = MaterialTheme.typography.titleMedium)
                        Text(model.status, style = MaterialTheme.typography.labelSmall, maxLines = 1,
                            overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.secondary)
                    }
                    if (model.monitors > 1) Box {
                        TextButton(onClick = { monitorMenu = true }, enabled = !model.sendingText) { Text("Pantalla ${model.monitor + 1}") }
                        DropdownMenu(monitorMenu, { monitorMenu = false }) {
                            repeat(model.monitors) { index ->
                                DropdownMenuItem(text = { Text("Pantalla ${index + 1}") }, onClick = {
                                    controls.finishDrag()
                                    model.selectMonitor(index)
                                    monitorMenu = false
                                })
                            }
                        }
                    }
                    TextButton(onClick = { controls.finishDrag(); model.disconnect() }) { Text("Salir") }
                }

                if (landscape) {
                    Row(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        DesktopCanvas(model, controls, mode, enabled, Modifier.weight(1f).fillMaxHeight())
                        Column(Modifier.width(176.dp).fillMaxHeight().verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            if (enabled) {
                                OutlinedButton(onClick = {
                                    controls.finishDrag()
                                    mode = if (mode == PointerMode.Trackpad) PointerMode.Direct else PointerMode.Trackpad
                                }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                                    Text(if (mode == PointerMode.Trackpad) "Panel táctil" else "Toque directo")
                                }
                                PointerButtons(controls, vertical = true)
                                OutlinedButton(onClick = { keyboardVisible = !keyboardVisible },
                                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text("Teclado") }
                            }
                            ZoomButtons(controls, Modifier.fillMaxWidth())
                        }
                    }
                } else {
                    DesktopCanvas(model, controls, mode, enabled, Modifier.weight(1f).fillMaxWidth())
                    if (enabled) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            PointerModePicker(mode, Modifier.weight(1f)) { controls.finishDrag(); mode = it }
                            OutlinedButton(onClick = { keyboardVisible = !keyboardVisible },
                                modifier = Modifier.heightIn(min = 48.dp)) { Text("Teclado") }
                        }
                        Text(
                            if (mode == PointerMode.Trackpad) "Desliza para mover · toca para clicar · dos dedos para desplazar"
                            else "Toca la pantalla · pellizca para acercar",
                            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.secondary,
                            modifier = Modifier.padding(horizontal = 4.dp),
                        )
                        PointerButtons(controls, vertical = false)
                    }
                    ZoomButtons(controls, Modifier.fillMaxWidth())
                }

                if (model.sendingText) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        LinearProgressIndicator(Modifier.weight(1f))
                        Text("Enviando texto", Modifier.padding(start = 8.dp), style = MaterialTheme.typography.labelMedium)
                        TextButton(onClick = model::cancelText) { Text("Cancelar resto") }
                    }
                }

                if (enabled && keyboardVisible) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(model.textDraft, { model.textDraft = it }, label = { Text("Escribir") },
                            modifier = Modifier.weight(1f).focusRequester(keyboardFocus), maxLines = 4,
                            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                            keyboardActions = KeyboardActions(onSend = { controls.finishDrag(); model.sendText() }))
                        TextButton(onClick = { controls.finishDrag(); model.sendText() }, enabled = model.textDraft.isNotEmpty()) { Text("Enviar") }
                        TextButton(onClick = { keyboardVisible = false; softwareKeyboard?.hide() }) { Text("Cerrar") }
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        for ((label, key) in listOf("Esc" to 1, "Tab" to 15, "Enter" to 28, "⌫" to 14,
                            "←" to 105, "↑" to 103, "↓" to 108, "→" to 106)) {
                            OutlinedButton(onClick = {
                                model.event("key", key, true)
                                model.event("key", key, false)
                            }, modifier = Modifier.heightIn(min = 48.dp)) { Text(label) }
                        }
                    }
                    LaunchedEffect(Unit) { keyboardFocus.requestFocus(); softwareKeyboard?.show() }
                }
            }
        }
    }
}

@Composable
private fun PointerModePicker(
    mode: PointerMode,
    modifier: Modifier = Modifier,
    select: (PointerMode) -> Unit,
) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        FilterChip(mode == PointerMode.Trackpad, { select(PointerMode.Trackpad) },
            label = { Text("Panel táctil", maxLines = 1) }, modifier = Modifier.weight(1.2f).heightIn(min = 48.dp))
        FilterChip(mode == PointerMode.Direct, { select(PointerMode.Direct) },
            label = { Text("Directo", maxLines = 1) }, modifier = Modifier.weight(1f).heightIn(min = 48.dp))
    }
}

@Composable
private fun PointerButtons(controls: PointerControls, vertical: Boolean) {
    val dragText = if (controls.dragging) "Soltar" else "Arrastrar"
    if (vertical) {
        Button({ controls.click() }, Modifier.fillMaxWidth().heightIn(min = 52.dp)) { Text("Clic") }
        OutlinedButton({ controls.click(RIGHT) }, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !controls.dragging) { Text("Clic derecho") }
        FilterChip(controls.dragging, controls::toggleDrag, { Text(dragText) },
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp))
    } else {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Button({ controls.click() }, Modifier.weight(1f).heightIn(min = 54.dp)) { Text("Clic") }
            OutlinedButton({ controls.click(RIGHT) }, Modifier.weight(1.2f).heightIn(min = 54.dp), enabled = !controls.dragging) { Text("Derecho") }
            FilterChip(controls.dragging, controls::toggleDrag, { Text(dragText) },
                modifier = Modifier.weight(1.2f).heightIn(min = 54.dp))
        }
    }
}

@Composable
private fun ZoomButtons(controls: PointerControls, modifier: Modifier = Modifier) {
    val zoomTenths = (controls.zoom * 10).roundToInt()
    val zoomLabel = if (zoomTenths % 10 == 0) "${zoomTenths / 10}×" else "${zoomTenths / 10f}×"
    val padding = PaddingValues(horizontal = 4.dp, vertical = 8.dp)
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
        OutlinedButton({ controls.scale(1f / 1.4f) }, Modifier.weight(1f).heightIn(min = 48.dp)
            .semantics { contentDescription = "Alejar" }, enabled = controls.zoom > MIN_ZOOM, contentPadding = padding) { Text("−") }
        OutlinedButton(controls::resetZoom, Modifier.weight(1.2f).heightIn(min = 48.dp)
            .semantics { contentDescription = "Restablecer zoom" }, contentPadding = padding) { Text(zoomLabel) }
        OutlinedButton({ controls.scale(1.4f) }, Modifier.weight(1f).heightIn(min = 48.dp)
            .semantics { contentDescription = "Acercar" }, enabled = controls.zoom < MAX_ZOOM, contentPadding = padding) { Text("+") }
    }
}

@Composable
private fun DesktopCanvas(
    model: RemoteModel,
    controls: PointerControls,
    mode: PointerMode,
    input: Boolean,
    modifier: Modifier,
) {
    val bitmap = model.frame
    val image = remember(bitmap) { bitmap?.asImageBitmap() }
    val aspect = bitmap?.let { it.width.toFloat() / it.height } ?: 16f / 9f
    val currentAspect by rememberUpdatedState(aspect)
    val focus = remember { FocusRequester() }

    Box(modifier.clipToBounds().background(Color.Black), contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize().focusRequester(focus).onPreviewKeyEvent { event ->
            val native = event.nativeKeyEvent
            if (!input || native.scanCode <= 0) false else {
                model.event("key", native.scanCode, event.type == KeyEventType.KeyDown)
                true
            }
        }.focusable().semantics { contentDescription = "Escritorio remoto" }.pointerInput(mode, input, controls) {
            val slop = viewConfiguration.touchSlop
            awaitPointerEventScope {
                var origin = Offset.Zero
                var start = 0L
                var maxFingers = 0
                var moved = false
                var multi = MultiGesture.Undecided
                var zoomProduct = 1f
                var multiPan = Offset.Zero
                var mouseButton = 0
                try {
                    while (true) {
                        val event = awaitPointerEvent()
                        controls.aspect = currentAspect
                        controls.resize(Size(size.width.toFloat(), size.height.toFloat()))
                        val viewport = controls.viewport() ?: continue
                        val mouse = event.changes.firstOrNull { it.type == PointerType.Mouse }
                        if (mouse != null && input) {
                            if (viewport.contains(mouse.position) || mouseButton != 0) {
                                controls.move(viewport.toDesktop(mouse.position), keepVisible = false)
                                if (mouse.changedToDown()) {
                                    focus.requestFocus()
                                    mouseButton = if (event.buttons.isSecondaryPressed) RIGHT else LEFT
                                    model.event("button", mouseButton, true)
                                }
                                if (mouseButton != 0 && mouse.changedToUp()) {
                                    model.event("button", mouseButton, false)
                                    mouseButton = 0
                                }
                                if (event.type == PointerEventType.Scroll) controls.scroll(mouse.scrollDelta * 18f)
                                mouse.consume()
                            }
                            continue
                        }
                        val touches = event.changes.filter { it.type != PointerType.Mouse && it.pressed }
                        val previous = event.changes.filter { it.type != PointerType.Mouse && it.previousPressed }
                        if (previous.isEmpty() && touches.isNotEmpty()) {
                            origin = touches.first().position
                            start = touches.first().uptimeMillis
                            maxFingers = touches.size
                            moved = false
                            multi = MultiGesture.Undecided
                            zoomProduct = 1f
                            multiPan = Offset.Zero
                            if (input) focus.requestFocus()
                        }
                        maxFingers = maxOf(maxFingers, touches.size, previous.size)
                        if (touches.size >= 2 && previous.size >= 2) {
                            val pan = event.calculatePan()
                            val ratio = event.calculateZoom()
                            zoomProduct *= ratio
                            multiPan += pan
                            if (multi == MultiGesture.Undecided) {
                                if (abs(zoomProduct - 1f) > 0.055f) {
                                    multi = MultiGesture.Zoom
                                    val now = event.calculateCentroid()
                                    controls.scale(zoomProduct, now - multiPan, now)
                                } else if (multiPan.getDistance() > slop) {
                                    multi = MultiGesture.Scroll
                                    if ((!input || mode == PointerMode.Direct) && controls.zoom > MIN_ZOOM) {
                                        val now = event.calculateCentroid()
                                        controls.scale(1f, now - multiPan, now)
                                    } else if (input) controls.scroll(multiPan * -0.65f)
                                }
                            } else if (multi == MultiGesture.Zoom) {
                                val now = event.calculateCentroid()
                                controls.scale(ratio, now - pan, now)
                            } else if ((!input || mode == PointerMode.Direct) && controls.zoom > MIN_ZOOM) {
                                val now = event.calculateCentroid()
                                controls.scale(1f, now - pan, now)
                            } else if (input) controls.scroll(pan * -0.65f)
                            moved = moved || multi != MultiGesture.Undecided
                        } else if (input && maxFingers == 1 && touches.size == 1 && previous.size == 1) {
                            val change = touches.first()
                            val delta = change.position - change.previousPosition
                            val fromOrigin = change.position - origin
                            if (moved || fromOrigin.getDistance() > slop) {
                                val step = if (moved) delta else fromOrigin
                                moved = true
                                if (mode == PointerMode.Trackpad) {
                                    val elapsed = max(1L, change.uptimeMillis - change.previousUptimeMillis)
                                    // Slow motion is precise; faster swipes cover the desktop.
                                    val speed = step.getDistance() / density / elapsed
                                    val gain = (0.45f + speed * 1.8f).coerceIn(0.45f, 1.8f)
                                    controls.move(controls.cursor + viewport.trackpadDelta(step, gain), keepVisible = true)
                                } else if (viewport.contains(change.position) || controls.dragging) {
                                    controls.move(viewport.toDesktop(change.position), keepVisible = true)
                                }
                            }
                        }
                        if (touches.isEmpty() && previous.isNotEmpty()) {
                            val change = event.changes.first()
                            if (input && !moved && change.uptimeMillis - start <= 500 && maxFingers in 1..2) {
                                if (maxFingers == 2) controls.click(RIGHT)
                                else if (mode == PointerMode.Trackpad) controls.click()
                                else if (viewport.contains(origin)) {
                                    controls.move(viewport.toDesktop(origin), keepVisible = false)
                                    controls.click()
                                }
                            }
                            maxFingers = 0
                        }
                        event.changes.forEach { it.consume() }
                    }
                } finally {
                    if (mouseButton != 0) model.event("button", mouseButton, false)
                }
            }
        }) {
            controls.aspect = aspect
            controls.resize(size)
            val viewport = controls.viewport(size) ?: return@Canvas
            if (image != null) {
                drawImage(image, dstOffset = IntOffset(viewport.left.roundToInt(), viewport.top.roundToInt()),
                    dstSize = IntSize(viewport.width.roundToInt().coerceAtLeast(1), viewport.height.roundToInt().coerceAtLeast(1)),
                    filterQuality = FilterQuality.Medium)
                if (input && (controls.positioned || mode == PointerMode.Trackpad)) {
                    val point = viewport.toView(controls.cursor)
                    val scale = 1.dp.toPx()
                    val pointer = Path().apply {
                        moveTo(point.x, point.y)
                        lineTo(point.x + 5 * scale, point.y + 22 * scale)
                        lineTo(point.x + 10 * scale, point.y + 14 * scale)
                        lineTo(point.x + 18 * scale, point.y + 15 * scale)
                        close()
                    }
                    drawPath(pointer, Color.Black, style = Stroke(2.8.dp.toPx()))
                    drawPath(pointer, if (controls.dragging) Color(0xFFC9ADEB) else Color.White)
                }
            }
        }
        if (image == null) Text("Esperando imagen", color = Color.LightGray)
    }
}
