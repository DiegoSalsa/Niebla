package org.niebla.remote

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import org.junit.Assert.*
import org.junit.Test

class RemoteViewportTest {
    private val phone = Size(360f, 640f)
    private val aspect = 16f / 9f

    @Test fun fitMapsScreenEdgesAndIgnoresLetterbox() {
        val viewport = RemoteViewport(phone, aspect, 1f, screenCenter)
        assertEquals(360f, viewport.width, 0.01f)
        assertEquals(202.5f, viewport.height, 0.01f)
        assertFalse(viewport.contains(Offset(180f, 40f)))
        val point = Offset(0.83f, 0.12f)
        assertOffset(point, viewport.toDesktop(viewport.toView(point)))
    }

    @Test fun zoomPreservesPointUnderFingerWhenImageCanPan() {
        val landscape = Size(640f, 360f)
        val before = RemoteViewport(landscape, aspect, 2f, screenCenter)
        val anchor = Offset(380f, 200f)
        val next = RemoteViewport(landscape, aspect, 3f, screenCenter)
        val center = before.centerForZoom(next, anchor, anchor)
        val after = RemoteViewport(landscape, aspect, 3f, center)
        assertOffset(before.toDesktop(anchor), after.toDesktop(anchor))
    }

    @Test fun zoomProvidesMorePrecisePointerMotion() {
        val normal = RemoteViewport(phone, aspect, 1f, screenCenter)
        val zoomed = RemoteViewport(phone, aspect, 3f, screenCenter)
        val finger = Offset(30f, 20f)
        assertOffset(normal.trackpadDelta(finger, 0.5f) / 3f, zoomed.trackpadDelta(finger, 0.5f))
        assertOffset(Offset(0f, 1f), Offset(-1f, 2f).onScreen())
    }

    @Test fun followPansToKeepPointerVisibleAtEdges() {
        val viewport = RemoteViewport(phone, aspect, 4f, screenCenter)
        val point = Offset(0.96f, 0.92f)
        val center = viewport.follow(point)
        val moved = RemoteViewport(phone, aspect, 4f, center)
        assertTrue(moved.toView(point).x in 0f..phone.width)
        assertTrue(moved.toView(point).y in 0f..phone.height)
    }

    private fun assertOffset(expected: Offset, actual: Offset) {
        assertEquals(expected.x, actual.x, 0.0001f)
        assertEquals(expected.y, actual.y, 0.0001f)
    }
}
