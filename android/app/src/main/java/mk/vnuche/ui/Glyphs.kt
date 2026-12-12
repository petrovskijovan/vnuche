package mk.vnuche.ui

import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect

/** Hand-drawn icons, so the app needs no icon library and no emoji font. */

@Composable
fun MicGlyph(modifier: Modifier, color: Color = Color.White) = Canvas(modifier) {
    val w = size.width
    val h = size.height
    val stroke = w * 0.09f
    val bodyW = w * 0.38f
    val bodyH = h * 0.56f
    drawRoundRect(
        color, topLeft = Offset((w - bodyW) / 2, 0f), size = Size(bodyW, bodyH),
        cornerRadius = CornerRadius(bodyW / 2),
    )
    val arcW = w * 0.66f
    drawArc(
        color, startAngle = 0f, sweepAngle = 180f, useCenter = false,
        topLeft = Offset((w - arcW) / 2, h * 0.16f), size = Size(arcW, h * 0.56f),
        style = Stroke(stroke, cap = StrokeCap.Round),
    )
    drawLine(color, Offset(w / 2, h * 0.72f), Offset(w / 2, h * 0.92f), stroke, StrokeCap.Round)
    drawLine(color, Offset(w * 0.32f, h * 0.94f), Offset(w * 0.68f, h * 0.94f), stroke, StrokeCap.Round)
}

@Composable
fun StopGlyph(modifier: Modifier, color: Color = Color.White) = Canvas(modifier) {
    val s = size.minDimension * 0.7f
    drawRoundRect(
        color, topLeft = Offset((size.width - s) / 2, (size.height - s) / 2), size = Size(s, s),
        cornerRadius = CornerRadius(s * 0.2f),
    )
}

/** Capsule split in two colours: the medication reminder marker. */
@Composable
fun PillGlyph(modifier: Modifier, left: Color = Color.White, right: Color = Color.White.copy(alpha = 0.6f)) =
    Canvas(modifier) {
        val w = size.width
        val h = size.height * 0.46f
        val top = (size.height - h) / 2
        val r = CornerRadius(h / 2)
        drawRoundRect(right, topLeft = Offset(0f, top), size = Size(w, h), cornerRadius = r)
        clipRect(right = w / 2) {
            drawRoundRect(left, topLeft = Offset(0f, top), size = Size(w, h), cornerRadius = r)
        }
    }

/** Three bouncing dots while the assistant thinks; [phase] runs 0..1. */
@Composable
fun DotsGlyph(modifier: Modifier, phase: Float, color: Color = Color.White) = Canvas(modifier) {
    val r = size.width * 0.09f
    for (i in 0..2) {
        val t = ((phase + i * 0.2f) % 1f)
        val lift = if (t < 0.5f) t * 2 else (1 - t) * 2
        drawCircle(
            color, radius = r,
            center = Offset(size.width * (0.2f + i * 0.3f), size.height / 2 - lift * size.height * 0.22f),
        )
    }
}
