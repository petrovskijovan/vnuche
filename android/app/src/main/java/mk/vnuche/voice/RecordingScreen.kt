package mk.vnuche.voice

import android.os.SystemClock
import android.provider.Settings
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.home.HomeUi
import mk.vnuche.ui.Bv
import mk.vnuche.ui.HelpButton
import mk.vnuche.ui.StopGlyph
import kotlinx.coroutines.delay
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sqrt

/** Bar heights (dp) of the sound wave, from the mockup (Snimanje.dc.html). */
private val BAR_HEIGHTS = floatArrayOf(20f, 34f, 46f, 28f, 40f, 48f, 30f, 44f, 26f, 38f, 18f)
private const val BAR_WIDTH_DP = 7f
private const val BAR_GAP_DP = 6f
private const val WAVE_HEIGHT_DP = 48f

/**
 * Screen 3 (Снимање): everything else disappears. Title, sound waves driven by the real mic level,
 * a big pulsing "Готово" button and an elapsed timer. HELP stays at the bottom.
 */
@Composable
fun RecordingScreen(ui: HomeUi, onDone: () -> Unit, onSos: () -> Unit) {
    val reduceMotion = rememberReduceMotion()
    val level by rememberUpdatedState(ui.micLevel)

    // One frame clock drives the waves, the rings and the level smoothing.
    val timeSec = remember { mutableFloatStateOf(0f) }
    val smooth = remember { mutableFloatStateOf(0f) }
    LaunchedEffect(Unit) {
        val start = withFrameNanos { it }
        var last = start
        while (true) {
            withFrameNanos { now ->
                val dt = ((now - last) / 1e9f).coerceIn(0f, 0.1f)
                last = now
                timeSec.floatValue = (now - start) / 1e9f
                // RMS is linear; sqrt makes normal speech fill the bars. Fast attack, slow release.
                val target = sqrt(level.coerceIn(0f, 1f))
                val rate = if (target > smooth.floatValue) 18f else 5f
                smooth.floatValue += (target - smooth.floatValue) * (rate * dt).coerceAtMost(1f)
            }
        }
    }

    Column(
        Modifier.fillMaxSize().background(Bv.Paper).safeDrawingPadding()
            .padding(start = Bv.ScreenPadding, end = Bv.ScreenPadding, top = Bv.ScreenPadding, bottom = 22.dp),
        verticalArrangement = Arrangement.spacedBy(Bv.Gap),
    ) {
        Column(
            Modifier.weight(1f).fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(28.dp, Alignment.CenterVertically),
        ) {
            Text(
                "Ве слушам…",
                color = Bv.GreenDark, fontSize = 28.sp, fontWeight = FontWeight.ExtraBold,
                modifier = Modifier.semantics { heading() },
            )
            SoundWave(timeSec = { timeSec.floatValue }, level = { smooth.floatValue }, reduceMotion = reduceMotion)
            DoneButton(timeSec = { timeSec.floatValue }, reduceMotion = reduceMotion, onDone = onDone)
            ElapsedTimer(ui.recordingSince)
        }
        HelpButton(onSos)
    }
}

/** 11 rounded bars; height = idle wobble (mockup's 1 s staggered bounce) scaled by the mic level. */
@Composable
private fun SoundWave(timeSec: () -> Float, level: () -> Float, reduceMotion: Boolean) {
    val width = BAR_HEIGHTS.size * BAR_WIDTH_DP + (BAR_HEIGHTS.size - 1) * BAR_GAP_DP
    Canvas(Modifier.width(width.dp).height(WAVE_HEIGHT_DP.dp).clearAndSetSemantics { }) {
        val t = timeSec()
        val amp = 0.3f + 0.7f * level()
        val barW = BAR_WIDTH_DP.dp.toPx()
        val step = barW + BAR_GAP_DP.dp.toPx()
        val midY = size.height / 2f
        BAR_HEIGHTS.forEachIndexed { i, h ->
            val wobble = if (reduceMotion) 0.5f else 0.5f - 0.5f * cos(2f * PI.toFloat() * (t - i * 0.09f))
            val scale = 0.3f + 0.7f * amp * (0.55f + 0.45f * wobble)
            val barH = (h.dp.toPx() * scale).coerceAtLeast(barW)
            val r = minOf(4.dp.toPx(), barH / 2f)
            drawRoundRect(
                color = Bv.Green,
                topLeft = Offset(i * step, midY - barH / 2f),
                size = Size(barW, barH),
                cornerRadius = CornerRadius(r, r),
            )
        }
    }
}

/** 170 dp dark-green circle with a stop square and "Готово"; two rings pulse outward behind it. */
@Composable
private fun DoneButton(timeSec: () -> Float, reduceMotion: Boolean, onDone: () -> Unit) {
    val haptic = LocalHapticFeedback.current
    Box(Modifier.size(190.dp), contentAlignment = Alignment.Center) {
        if (!reduceMotion) {
            Canvas(Modifier.size(190.dp)) {
                val base = size.minDimension / 2f
                for (offset in floatArrayOf(0f, 0.5f)) {
                    // ring: scale 1 -> 1.7, opacity .55 -> 0 over 1.8 s, ease-out.
                    val p = ((timeSec() / 1.8f) + offset) % 1f
                    val eased = 1f - (1f - p) * (1f - p)
                    drawCircle(Bv.Green, radius = base * (1f + 0.7f * eased), alpha = 0.55f * (1f - eased))
                }
            }
        }
        Column(
            Modifier.size(170.dp).clip(CircleShape).background(Bv.GreenDark)
                .clickable(role = Role.Button) { haptic.performHapticFeedback(HapticFeedbackType.LongPress); onDone() }
                .semantics(mergeDescendants = true) { contentDescription = "Готово, испрати ја пораката" },
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterVertically),
        ) {
            StopGlyph(Modifier.size(44.dp))
            Text("Готово", color = Bv.White, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        }
    }
}

/** "0:07" since recording started, tabular digits so it does not jitter. */
@Composable
private fun ElapsedTimer(since: Long?) {
    val nowMs = remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(since) {
        while (true) {
            nowMs.longValue = SystemClock.elapsedRealtime()
            delay(250)
        }
    }
    val secs = if (since == null) 0L else ((nowMs.longValue - since) / 1000L).coerceAtLeast(0L)
    Text(
        "%d:%02d".format(secs / 60, secs % 60),
        style = TextStyle(fontFeatureSettings = "tnum"),
        color = Bv.TextMuted, fontSize = 22.sp, fontWeight = FontWeight.Bold,
    )
}

/** True when the user turned animations off (developer options or accessibility "remove animations"). */
@Composable
private fun rememberReduceMotion(): Boolean {
    val context = LocalContext.current
    return remember(context) {
        Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
    }
}
