package org.niebla.remote

import org.junit.Assert.*
import org.junit.Test

class RemoteInputQueueTest {
    @Test fun longTextPreservesEveryCharacterAndKeystroke() {
        val queue = RemoteInputQueue()
        val message = "Niebla 123 áñ ".repeat(1000)
        queue.addText(message)

        val result = ArrayList<RemoteInputEvent>()
        while (!queue.isEmpty) {
            val batch = queue.drain(maxEvents = 128, maxTextEvents = 24)
            assertTrue(batch.isNotEmpty())
            assertTrue(batch.size <= 24)
            assertEquals(0, batch.size % 2)
            result.addAll(batch)
        }
        assertFalse(queue.hasText)
        assertEquals(message.length * 2, result.size)
        val decoded = result.chunked(2).map { (down, up) ->
            assertEquals("keysym", down.kind)
            assertEquals(down.a, up.a)
            assertEquals(true, down.b)
            assertEquals(false, up.b)
            (down.a as Int).toChar()
        }.joinToString("")
        assertEquals(message, decoded)
    }

    @Test fun unicodeAndLineBreaksAreEncodedWithoutSplittingSurrogatePairs() {
        val queue = RemoteInputQueue()
        queue.addText("A😀\r\nñ\tβ")
        val symbols = queue.drain().filter { it.b == true }.map { it.a }
        assertEquals(listOf('A'.code, 0x0101f600, 0xff0d, 'ñ'.code, 0xff09, 0x010003b2), symbols)
    }

    @Test fun textRetainsOrderingWithClickAndPointerEvents() {
        val queue = RemoteInputQueue()
        val click = RemoteInputEvent("button", 0x110, true)
        val move = RemoteInputEvent("absolute", 0.5, 0.4)
        assertTrue(queue.add(click))
        queue.addText("abc")
        assertTrue(queue.add(move))
        assertEquals(listOf(click, RemoteInputEvent.keysym('a'.code, true), RemoteInputEvent.keysym('a'.code, false)),
            queue.drain(maxEvents = 4, maxTextEvents = 4))
        assertEquals(listOf(
            RemoteInputEvent.keysym('b'.code, true), RemoteInputEvent.keysym('b'.code, false),
            RemoteInputEvent.keysym('c'.code, true), RemoteInputEvent.keysym('c'.code, false), move
        ), queue.drain())
    }

    @Test fun cancellingTextKeepsOtherInputAndDoesNotLeaveKeysPressed() {
        val queue = RemoteInputQueue()
        queue.addText("a".repeat(5000))
        val click = RemoteInputEvent("button", 0x110, false)
        queue.add(click)
        assertEquals(0, queue.drain(maxEvents = 1).size)
        val batch = queue.drain(maxEvents = 3)
        assertEquals(listOf(RemoteInputEvent.keysym('a'.code, true), RemoteInputEvent.keysym('a'.code, false)), batch)
        queue.cancelText()
        assertFalse(queue.hasText)
        assertEquals(listOf(click), queue.drain())
        assertTrue(queue.isEmpty)
    }
}
