package mk.vnuche.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import mk.vnuche.util.MkDate
import java.time.LocalDateTime

/**
 * Shared building blocks of the redesign (design/baba-vero-dizajn). Every screen uses these so the
 * top bar and HELP button look the same everywhere.
 */

/** Current time, ticking every second. */
@Composable
fun rememberNow(): LocalDateTime {
    val now by produceState(LocalDateTime.now()) {
        while (true) { value = LocalDateTime.now(); delay(1_000) }
    }
    return now
}

/** Thin green bar: time left (44 sp, 800), date without weekday right ("12 декември"). No greeting. */
@Composable
fun TopBar(now: LocalDateTime, modifier: Modifier = Modifier) {
    Row(
        modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(Bv.GreenDark)
            .padding(horizontal = 20.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(MkDate.clock(now.toLocalTime()), color = Color.White, fontSize = 44.sp, fontWeight = FontWeight.ExtraBold, lineHeight = 44.sp, letterSpacing = (-1).sp)
        Text(MkDate.shortDate(now.toLocalDate()), color = Bv.OnGreenMuted, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
    }
}

/** Red HELP bar, 76 dp, full width. Must be visible on every screen. */
@Composable
fun HelpButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    val haptic = LocalHapticFeedback.current
    Row(
        modifier.fillMaxWidth().height(76.dp).clip(RoundedCornerShape(24.dp)).background(Bv.Red)
            .clickable(role = Role.Button) { haptic.performHapticFeedback(HapticFeedbackType.LongPress); onClick() }
            .semantics { contentDescription = "Помош" },
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        AlertGlyph(Modifier.size(34.dp))
        Box(Modifier.size(14.dp))
        Text("ПОМОШ", color = Color.White, fontSize = 30.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 3.sp)
    }
}

/** Icon of an [OutlinePill]. */
enum class PillIcon { BACK, CLOSE }

/** White outlined button next to a screen title: "Назад" (screen 2) and "Заврши" (screen 4). */
@Composable
fun OutlinePill(text: String, icon: PillIcon, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(16.dp)
    Row(
        modifier.height(56.dp).clip(shape).background(Bv.White).border(2.dp, Bv.GreenDark, shape)
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 18.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon == PillIcon.BACK) ChevronGlyph(Modifier.size(20.dp), Bv.GreenDark, left = true)
        else CloseGlyph(Modifier.size(20.dp), Bv.GreenDark)
        Box(Modifier.size(6.dp))
        Text(text, color = Bv.GreenDark, fontSize = 17.sp, fontWeight = FontWeight.ExtraBold)
    }
}

/** Title row under the top bar: big title left, pill button right. */
@Composable
fun ScreenTitle(title: String, pill: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = Bv.Text, fontSize = 26.sp, fontWeight = FontWeight.ExtraBold)
        pill()
    }
}

// ---------------------------------------------------------------- outline glyphs (stroke ~2.5)

/** Circle with "!" (HELP). */
@Composable
fun AlertGlyph(modifier: Modifier, color: Color = Color.White) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.1f
    drawCircle(color, radius = s * 0.42f, style = Stroke(w))
    drawLine(color, Offset(s / 2, s * 0.29f), Offset(s / 2, s * 0.54f), w, StrokeCap.Round)
    drawLine(color, Offset(s / 2, s * 0.71f), Offset(s / 2 + 0.01f, s * 0.71f), w, StrokeCap.Round)
}

/** Chevron pointing right, or left with [left] ("Назад", the "лизгај" hint). */
@Composable
fun ChevronGlyph(modifier: Modifier, color: Color, left: Boolean = false) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.12f
    val (x1, x2) = if (left) s * 0.62f to s * 0.38f else s * 0.38f to s * 0.62f
    drawLine(color, Offset(x1, s * 0.25f), Offset(x2, s * 0.5f), w, StrokeCap.Round)
    drawLine(color, Offset(x2, s * 0.5f), Offset(x1, s * 0.75f), w, StrokeCap.Round)
}

/** An X: "Заврши". */
@Composable
fun CloseGlyph(modifier: Modifier, color: Color) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.12f
    drawLine(color, Offset(s * 0.25f, s * 0.25f), Offset(s * 0.75f, s * 0.75f), w, StrokeCap.Round)
    drawLine(color, Offset(s * 0.75f, s * 0.25f), Offset(s * 0.25f, s * 0.75f), w, StrokeCap.Round)
}
