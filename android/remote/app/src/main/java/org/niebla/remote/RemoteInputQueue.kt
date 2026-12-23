package org.niebla.remote

import kotlin.math.abs

internal data class RemoteInputEvent(val kind: String, val a: Any, val b: Any) {
    companion object {
        fun keysym(symbol: Int, pressed: Boolean) = RemoteInputEvent("keysym", symbol, pressed)
    }
}

/** Keep text in its original form and encode complete keystrokes only as each poll needs them. */
internal class RemoteInputQueue {
    private sealed interface Pending {
        data class Event(val input: RemoteInputEvent) : Pending
        class Text(val value: String, var offset: Int = 0) : Pending
    }

    private val pending = ArrayDeque<Pending>()
    private var eventCount = 0
    private var textCount = 0

    val hasText get() = textCount > 0
    val isEmpty get() = pending.isEmpty()

    fun add(event: RemoteInputEvent): Boolean {
        val previous = (pending.lastOrNull() as? Pending.Event)?.input
        if (event.kind == "absolute" && previous?.kind == "absolute") {
            pending.removeLast()
            pending.addLast(Pending.Event(event))
            return true
        }
        if (event.kind == "scroll" && previous?.kind == "scroll") {
            val x = (previous.a as Number).toDouble() + (event.a as Number).toDouble()
            val y = (previous.b as Number).toDouble() + (event.b as Number).toDouble()
            if (abs(x) <= 4096 && abs(y) <= 4096) {
                pending.removeLast()
                pending.addLast(Pending.Event(RemoteInputEvent("scroll", x, y)))
                return true
            }
        }
        if (eventCount >= 128) return false
        pending.addLast(Pending.Event(event))
        eventCount++
        return true
    }

    fun addText(value: String) {
        if (value.isEmpty()) return
        pending.addLast(Pending.Text(value))
        textCount++
    }

    fun drain(maxEvents: Int = 128, maxTextEvents: Int = 24): List<RemoteInputEvent> {
        val result = ArrayList<RemoteInputEvent>()
        var remainingTextEvents = maxTextEvents
        while (result.size < maxEvents) {
            when (val head = pending.firstOrNull()) {
                is Pending.Event -> {
                    result.add(head.input)
                    pending.removeFirst()
                    eventCount--
                }
                is Pending.Text -> {
                    // Reserve both press and release so no key remains down between polls.
                    if (maxEvents - result.size < 2 || remainingTextEvents < 2) break
                    val codePoint = head.value.codePointAt(head.offset)
                    head.offset += Character.charCount(codePoint)
                    // Treat the CRLF line break as a single Enter.
                    if (codePoint == '\r'.code && head.value.getOrNull(head.offset) == '\n') head.offset++
                    val symbol = keysymFor(codePoint)
                    result.add(RemoteInputEvent.keysym(symbol, true))
                    result.add(RemoteInputEvent.keysym(symbol, false))
                    remainingTextEvents -= 2
                    if (head.offset >= head.value.length) {
                        pending.removeFirst()
                        textCount--
                    }
                }
                null -> break
            }
        }
        return result
    }

    fun cancelText() {
        pending.removeAll { it is Pending.Text }
        textCount = 0
    }

    fun clear() {
        pending.clear()
        textCount = 0
        eventCount = 0
    }

    private fun keysymFor(codePoint: Int): Int = when (codePoint) {
        '\r'.code, '\n'.code -> 0xff0d
        '\t'.code -> 0xff09
        '\b'.code -> 0xff08
        in 0x20..0x7e, in 0xa0..0xff -> codePoint
        else -> codePoint or 0x01000000
    }
}
