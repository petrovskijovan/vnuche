package mk.vnuche.home

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.data.DoseSlot
import mk.vnuche.ui.Bv
import mk.vnuche.ui.ChevronGlyph
import mk.vnuche.ui.rememberNow
import mk.vnuche.util.MkDate
import java.time.Duration
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/** Soft amber halo around the reminder (box-shadow 0 0 0 6px #FBE3B0 in MainPredLek.dc.html). */
private val AmberHalo = Color(0xFFFBE3B0)

/**
 * The "Мои лекови" button on the home screen (screen 1). Inside the reminder window ([due] != null)
 * it turns into the amber reminder (screen 1b); once a dose is past its time and not taken
 * ([late]) it turns red. Tapping any state opens screen 2.
 */
@Composable
fun MedsEntry(next: DoseSlot?, due: DoseSlot?, onClick: () -> Unit, modifier: Modifier = Modifier, late: DoseSlot? = null) {
    val shape = RoundedCornerShape(22.dp)
    // A late dose turns the button red, unless an upcoming dose is about to be due (amber wins then).
    val dueIsLate = due != null && due.date.atTime(due.time).isBefore(rememberNow())
    val red = if (due == null || dueIsLate) (if (dueIsLate) due else late) else null
    if (red != null) {
        val headline = "Задоцнето · ${MkDate.clock(red.time)}"
        val label = medLabel(red)
        EntryRow(
            modifier = modifier.clip(shape).background(Bv.LateBg).border(3.dp, Bv.Red, shape),
            description = "Задоцнет лек. ${MkDate.clock(red.time)}. $label",
            onClick = onClick,
            iconBg = Bv.Red,
            iconColor = Bv.White,
            chevron = Bv.LateText,
        ) {
            Text(headline, color = Bv.LateText, fontSize = 15.sp, fontWeight = FontWeight.Bold)
            Text(
                label, color = Bv.LateText, fontSize = 20.sp, fontWeight = FontWeight.Bold,
                lineHeight = 24.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }
    } else if (due != null) {
        // The minute only changes once a minute, so the text below recomposes at most that often.
        val minute = rememberNow().truncatedTo(ChronoUnit.MINUTES)
        val headline = reminderHeadline(due, minute)
        val label = medLabel(due)
        EntryRow(
            modifier = modifier
                .drawBehind {
                    val ring = 6.dp.toPx()
                    drawRoundRect(
                        AmberHalo,
                        topLeft = Offset(-ring, -ring),
                        size = Size(size.width + 2 * ring, size.height + 2 * ring),
                        cornerRadius = CornerRadius(22.dp.toPx() + ring),
                    )
                }
                .clip(shape).background(Bv.AmberBg).border(3.dp, Bv.Amber, shape),
            description = "Време е за лек. $headline. $label",
            onClick = onClick,
            iconBg = Bv.Amber,
            iconColor = Bv.White,
            chevron = Bv.AmberText,
        ) {
            Text(headline, color = Bv.AmberText, fontSize = 15.sp, fontWeight = FontWeight.Bold)
            Text(
                label, color = Bv.AmberTextDark, fontSize = 20.sp, fontWeight = FontWeight.Bold,
                lineHeight = 24.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }
    } else {
        val subtitle = next?.let { "Следен во ${MkDate.clock(it.time)}" } ?: "Нема повеќе за денес"
        EntryRow(
            modifier = modifier.shadow(1.dp, shape).clip(shape).background(Bv.White),
            description = "Мои лекови. $subtitle",
            onClick = onClick,
            iconBg = Bv.GreenPale,
            iconColor = Bv.GreenDark,
            chevron = Bv.TextMuted,
        ) {
            Text("Мои лекови", color = Bv.Text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Text(subtitle, color = Bv.TextMuted, fontSize = 15.sp)
        }
    }
}

@Composable
private fun EntryRow(
    modifier: Modifier,
    description: String,
    onClick: () -> Unit,
    iconBg: Color,
    iconColor: Color,
    chevron: Color,
    texts: @Composable () -> Unit,
) {
    Row(
        modifier.fillMaxWidth().heightIn(min = 76.dp)
            .clickable(role = Role.Button, onClick = onClick)
            .clearAndSetSemantics {
                contentDescription = description
                role = Role.Button
                onClick { onClick(); true }
            }
            .padding(horizontal = 14.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(50.dp).clip(RoundedCornerShape(16.dp)).background(iconBg),
            contentAlignment = Alignment.Center,
        ) { PillOutlineGlyph(Modifier.size(26.dp), iconColor) }
        Column(Modifier.weight(1f)) { texts() }
        ChevronGlyph(Modifier.size(26.dp), chevron)
    }
}

/** "За 10 минути · 20:00", "Сега · 20:00" or "Пред 5 минути · 20:00". */
private fun reminderHeadline(slot: DoseSlot, now: LocalDateTime): String {
    val at = slot.date.atTime(slot.time)
    val minutes = Duration.between(now, at).toMinutes()
    val clock = MkDate.clock(slot.time)
    return when {
        minutes > 0 -> "За ${minutesText(minutes)} · $clock"
        minutes < 0 -> "Пред ${minutesText(-minutes)} · $clock"
        else -> "Сега · $clock"
    }
}

private fun minutesText(n: Long) = if (n == 1L) "1 минута" else "$n минути"

/** "Метформин (за шеќер)"; just the name when there is no purpose. */
private fun medLabel(slot: DoseSlot): String {
    val purpose = slot.med.purpose?.trim().orEmpty()
    return if (purpose.isEmpty()) slot.med.name else "${slot.med.name} ($purpose)"
}

/** Lucide "pill" outline (24x24 viewBox, stroke 2), as in the mockups. */
@Composable
private fun PillOutlineGlyph(modifier: Modifier, color: Color) {
    val paths = remember {
        listOf(
            PathParser().parsePathString("M10.5 20.5 3.5 13.5a5 5 0 0 1 7-7l7 7a5 5 0 0 1-7 7Z").toPath(),
            PathParser().parsePathString("m8.5 8.5 7 7").toPath(),
        )
    }
    Canvas(modifier) {
        val k = size.minDimension / 24f
        scale(k, pivot = Offset.Zero) {
            val stroke = Stroke(width = 2f, cap = StrokeCap.Round, join = StrokeJoin.Round)
            paths.forEach { drawPath(it, color, style = stroke) }
        }
    }
}
