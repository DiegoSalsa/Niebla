package org.niebla.remote

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import kotlin.math.min

internal val screenCenter = Offset(0.5f, 0.5f)
internal const val MIN_ZOOM = 1f
internal const val MAX_ZOOM = 4f

internal fun Offset.onScreen() = Offset(x.coerceIn(0f, 1f), y.coerceIn(0f, 1f))

/** Maps the desktop's normalized coordinates onto the visible portion of the image. */
internal class RemoteViewport(
    val area: Size,
    aspect: Float,
    val zoom: Float,
    center: Offset,
) {
    private val fittedWidth = min(area.width, area.height * aspect)
    val width = fittedWidth * zoom
    val height = fittedWidth / aspect * zoom
    val left = if (width <= area.width) (area.width - width) / 2
        else (area.width / 2 - center.x * width).coerceIn(area.width - width, 0f)
    val top = if (height <= area.height) (area.height - height) / 2
        else (area.height / 2 - center.y * height).coerceIn(area.height - height, 0f)

    val center = Offset(
        (area.width / 2 - left) / width,
        (area.height / 2 - top) / height,
    )

    fun toDesktop(point: Offset) = Offset((point.x - left) / width, (point.y - top) / height)
    fun toView(point: Offset) = Offset(left + point.x * width, top + point.y * height)

    fun contains(point: Offset): Boolean {
        val desktop = toDesktop(point)
        return desktop.x in 0f..1f && desktop.y in 0f..1f
    }

    fun trackpadDelta(delta: Offset, gain: Float) = Offset(delta.x * gain / width, delta.y * gain / height)

    /** Keep the image point under the gesture, even when scaling and panning together. */
    fun centerForZoom(newViewport: RemoteViewport, previousAnchor: Offset, newAnchor: Offset): Offset {
        val desktop = toDesktop(previousAnchor).onScreen()
        return Offset(
            desktop.x + (area.width / 2 - newAnchor.x) / newViewport.width,
            desktop.y + (area.height / 2 - newAnchor.y) / newViewport.height,
        ).onScreen()
    }

    /** Pan only when the cursor is near the viewport boundary. */
    fun follow(cursor: Offset): Offset {
        val point = toView(cursor)
        val marginX = min(area.width * 0.18f, 80f)
        val marginY = min(area.height * 0.18f, 80f)
        val target = Offset(
            point.x.coerceIn(marginX, area.width - marginX),
            point.y.coerceIn(marginY, area.height - marginY),
        )
        return (center + Offset((point.x - target.x) / width, (point.y - target.y) / height)).onScreen()
    }
}
