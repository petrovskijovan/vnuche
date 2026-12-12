package mk.vnuche.meds

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.data.DoseSlot
import mk.vnuche.home.HomeUi
import mk.vnuche.ui.Bv
import mk.vnuche.ui.HelpButton
import mk.vnuche.ui.OutlinePill
import mk.vnuche.ui.PillIcon
import mk.vnuche.ui.ScreenTitle
import mk.vnuche.ui.TopBar
import mk.vnuche.ui.rememberNow
import mk.vnuche.util.MkDate
import java.time.LocalDateTime

/** Minutes after a dose's time during which it still counts as "now" (same window as the home reminder). */
private const val GRACE_MINUTES = 60L

private enum class DoseState { TAKEN, FOCUS, MISSED, LATER }

/**
 * Screen 2 (design/baba-vero-dizajn/ekrani/Lekovi.dc.html): today's doses only.
 *
 * - Taken: white card, green "Земено" badge.
 * - Focus (amber card with the big "Го зедов лекот" button): the first dose not taken whose time
 *   is not more than [GRACE_MINUTES] in the past, i.e. the one due now or next.
 * - Missed (older, never confirmed): white card with a calm amber "Не е потврдено" note and an
 *   outlined "Го зедов лекот" button, so a late confirmation is still possible without alarm.
 * - Later: plain white card.
 *
 * Top bar, title row and HELP stay fixed; only the list scrolls.
 */
@Composable
fun MedsScreen(ui: HomeUi, onBack: () -> Unit, onTaken: (DoseSlot) -> Unit, onSos: () -> Unit) {
    val now = rememberNow()
    val focus = ui.doses.firstOrNull { !it.taken && !isOverdue(it, now) }
    val listState = rememberLazyListState()

    // Bring the dose that matters now into view when the screen opens (index 0 is the day label).
    val focusIndex = ui.doses.indexOf(focus)
    LaunchedEffect(focus?.key) {
        if (focusIndex > 0) listState.animateScrollToItem(focusIndex + 1)
    }

    Column(
        Modifier.fillMaxSize().background(Bv.Paper).safeDrawingPadding().padding(Bv.ScreenPadding),
        verticalArrangement = Arrangement.spacedBy(Bv.Gap),
    ) {
        TopBar(now)
        ScreenTitle("Лекови за денес") { OutlinePill("Назад", PillIcon.BACK, onBack) }

        if (ui.doses.isEmpty()) {
            EmptyState(Modifier.weight(1f).fillMaxWidth())
        } else {
            LazyColumn(
                Modifier.weight(1f).fillMaxWidth(),
                state = listState,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "day") {
                    Text(
                        "ДЕНЕС · ${MkDate.dayName(now.dayOfWeek).uppercase()}",
                        color = Bv.TextMuted, fontSize = 15.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.5.sp,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                }
                items(ui.doses, key = { it.key }) { slot ->
                    val state = when {
                        slot.taken -> DoseState.TAKEN
                        slot == focus -> DoseState.FOCUS
                        isOverdue(slot, now) -> DoseState.MISSED
                        else -> DoseState.LATER
                    }
                    DoseCard(slot, state) { onTaken(slot) }
                }
            }
        }

        HelpButton(onSos)
    }
}

private fun isOverdue(slot: DoseSlot, now: LocalDateTime): Boolean =
    now.isAfter(slot.date.atTime(slot.time).plusMinutes(GRACE_MINUTES))

/** "1 апче · за шеќер"; the model has no meal-relation field, so dose and purpose only. */
private fun detail(slot: DoseSlot): String =
    listOfNotNull(slot.med.dose, slot.med.purpose).filter { it.isNotBlank() }.joinToString(" · ")

@Composable
private fun DoseCard(slot: DoseSlot, state: DoseState, onTaken: () -> Unit) {
    val amber = state == DoseState.FOCUS
    val shape = RoundedCornerShape(20.dp)
    val base = Modifier.fillMaxWidth().clip(shape)
        .background(if (amber) Bv.AmberBg else Bv.White)
        .then(if (amber) Modifier.border(2.dp, Bv.AmberBorder, shape) else Modifier)
        .padding(horizontal = 16.dp, vertical = 14.dp)

    Column(base, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                MkDate.clock(slot.time),
                color = if (amber) Bv.AmberText else Bv.TextMuted,
                fontSize = 22.sp, fontWeight = FontWeight.ExtraBold,
                modifier = Modifier.width(72.dp),
            )
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(slot.med.name, color = if (amber) Bv.AmberTextDark else Bv.Text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                val d = detail(slot)
                if (d.isNotEmpty()) Text(d, color = if (amber) Bv.AmberText else Bv.TextMuted, fontSize = 16.sp)
                if (state == DoseState.MISSED) {
                    Text("Не е потврдено", color = Bv.AmberText, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                }
            }
            if (state == DoseState.TAKEN) {
                Spacer(Modifier.width(8.dp))
                CheckCircleGlyph(Modifier.size(26.dp), Bv.Green)
                Spacer(Modifier.width(6.dp))
                Text("Земено", color = Bv.Green, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            }
        }
        when (state) {
            DoseState.FOCUS -> TakenButton(onTaken, filled = true)
            DoseState.MISSED -> TakenButton(onTaken, filled = false)
            else -> Unit
        }
    }
}

/** Filled 64 dp for the dose due now; outlined 56 dp for an older unconfirmed one (less pull). */
@Composable
private fun TakenButton(onClick: () -> Unit, filled: Boolean) {
    val haptic = LocalHapticFeedback.current
    val shape = RoundedCornerShape(16.dp)
    val mod = Modifier.fillMaxWidth().height(if (filled) 64.dp else 56.dp).clip(shape)
        .then(if (filled) Modifier.background(Bv.GreenDark) else Modifier.background(Bv.White).border(2.dp, Bv.GreenDark, shape))
        .clickable(role = Role.Button) { haptic.performHapticFeedback(HapticFeedbackType.LongPress); onClick() }
    Box(mod, contentAlignment = Alignment.Center) {
        Text(
            "Го зедов лекот",
            color = if (filled) Color.White else Bv.GreenDark,
            fontSize = if (filled) 21.sp else 19.sp, fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
private fun EmptyState(modifier: Modifier) {
    Box(modifier, contentAlignment = Alignment.Center) {
        Text(
            "Денес немате лекови.",
            color = Bv.Text, fontSize = 22.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(Bv.White).padding(28.dp),
        )
    }
}

/** Outline circle with a tick ("Земено"). */
@Composable
private fun CheckCircleGlyph(modifier: Modifier, color: Color) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.1f
    drawCircle(color, radius = s * 0.42f, style = Stroke(w))
    drawLine(color, Offset(s * 0.33f, s * 0.5f), Offset(s * 0.46f, s * 0.63f), w, StrokeCap.Round)
    drawLine(color, Offset(s * 0.46f, s * 0.63f), Offset(s * 0.67f, s * 0.38f), w, StrokeCap.Round)
}
