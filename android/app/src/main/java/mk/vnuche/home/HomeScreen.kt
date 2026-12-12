package mk.vnuche.home

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.snapping.SnapPosition
import androidx.compose.foundation.gestures.snapping.rememberSnapFlingBehavior
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.scale
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import mk.vnuche.data.Contact
import mk.vnuche.ui.Bv
import mk.vnuche.ui.ChevronGlyph
import mk.vnuche.ui.HelpButton
import mk.vnuche.ui.MicGlyph
import mk.vnuche.ui.TopBar
import mk.vnuche.ui.rememberNow

/** Avatar circles, in order (design/baba-vero-dizajn/ekrani/Main.dc.html). */
private val AvatarColors = listOf(Color(0xFF1E7A55), Color(0xFF2D6CB5), Color(0xFF8E4AA8), Color(0xFFC2601E))
private val DashedBorder = Color(0xFF8FA89A)
private val HintText = Color(0xFF6B7A72)
private val CardShape = RoundedCornerShape(22.dp)
private val CardWidth = 136.dp
private val CardMinHeight = 148.dp
private val MicMax = 132.dp
private val MicMin = 72.dp

/**
 * Screen 1 (and 1b via [MedsEntry]): top bar, "Мои лекови", a horizontally snapping contact row,
 * the big mic and HELP. Fits 390x844 dp without scrolling; on short screens the mic shrinks first.
 */
@Composable
fun HomeScreen(
    ui: HomeUi,
    onMic: () -> Unit,
    onMeds: () -> Unit,
    onContact: (Contact) -> Unit,
    onSos: () -> Unit,
) {
    val now = rememberNow()
    // Horizontal padding is per child so the contact row can scroll edge to edge (margin: 0 -18px).
    val side = Modifier.padding(horizontal = Bv.ScreenPadding)
    Column(
        Modifier.fillMaxSize().background(Bv.Paper).safeDrawingPadding()
            .padding(top = Bv.ScreenPadding, bottom = 22.dp),
        verticalArrangement = Arrangement.spacedBy(Bv.Gap),
    ) {
        TopBar(now, side)
        MedsEntry(next = ui.nextDose, due = ui.dueDose, late = ui.lateDose, onClick = onMeds, modifier = side)
        Contacts(ui.contacts + ui.frequent, onContact, side)
        MicArea(onMic, Modifier.weight(1f).fillMaxWidth().then(side))
        HelpButton(onSos, side)
    }
}

// ---------------------------------------------------------------- contacts

@Composable
private fun Contacts(contacts: List<Contact>, onContact: (Contact) -> Unit, side: Modifier) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(side.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text(
                "КОНТАКТИ", color = Bv.TextMuted, fontSize = 15.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.5.sp,
                modifier = Modifier.semantics { heading() },
            )
            Row(Modifier.clearAndSetSemantics { }, verticalAlignment = Alignment.CenterVertically) {
                ChevronGlyph(Modifier.size(16.dp), HintText, left = true)
                Text("лизгај", color = HintText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(horizontal = 4.dp))
                ChevronGlyph(Modifier.size(16.dp), HintText)
            }
        }
        val state = rememberLazyListState()
        LazyRow(
            state = state,
            flingBehavior = rememberSnapFlingBehavior(state, SnapPosition.Start),
            contentPadding = PaddingValues(start = Bv.ScreenPadding, end = Bv.ScreenPadding, top = 2.dp, bottom = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            itemsIndexed(contacts) { i, c -> ContactCard(c, AvatarColors[i % AvatarColors.size]) { onContact(c) } }
            item { AddContactCard() }
        }
    }
}

/** Words that mark a relation ("ќерка ми", "синот", "д-р"), not a name. */
private val RelationWord = Regex(
    "(^|\\s)(ќерк\\w*|синот|син|внук\\w*|внуч\\w*|сопруг\\w*|маж|жена|сестр\\w*|брат\\w*|мајк\\w*|мама|тато|татко|" +
        "д-р|доктор\\w*|сосед\\w*|снаа|зет|кум\\w*|пријател\\w*|баба|дедо)(\\s|$)",
    RegexOption.IGNORE_CASE, // Android regex is Unicode-aware; the (?U) flag is not supported there
)

/**
 * (role, name) of a contact. Caregivers fill nickname/label both ways round
 * ("ќерка ми" + "Марија", or "Марко" + "синот"), so the field with a relation word is the role.
 */
private fun roleAndName(c: Contact): Pair<String, String> {
    val nick = c.nickname.trim()
    val label = c.label?.trim().orEmpty()
    return when {
        label.isEmpty() -> "" to nick
        else -> {
            val nickIsRole = RelationWord.containsMatchIn(nick)
            val labelIsRole = RelationWord.containsMatchIn(label)
            // Both look like roles ("докторката" / "д-р Ана Петровска"): the one with fewer words is the role.
            val nickWins = if (nickIsRole == labelIsRole) words(nick) < words(label) else nickIsRole
            if (nickWins) nick to label else label to nick
        }
    }
}

private fun words(s: String) = s.split(' ').count { it.isNotBlank() }

@Composable
private fun ContactCard(c: Contact, avatar: Color, onClick: () -> Unit) {
    val haptic = LocalHapticFeedback.current
    // Family contacts: role big ("ќерка ми"), name small. Phone-book contacts have no role.
    val (role, name) = roleAndName(c)
    val big = role.ifEmpty { name }
    val small = if (role.isNotEmpty()) name else if (c.fromPhone) "често" else ""
    val spoken = if (role.isNotEmpty()) "$role $name" else name
    Column(
        Modifier.width(CardWidth).heightIn(min = CardMinHeight)
            .shadow(1.dp, CardShape).clip(CardShape).background(Bv.White)
            .clickable(role = Role.Button) { haptic.performHapticFeedback(HapticFeedbackType.LongPress); onClick() }
            .clearAndSetSemantics { contentDescription = "Јави се: $spoken"; this.role = Role.Button }
            .padding(start = 10.dp, end = 10.dp, top = 16.dp, bottom = 14.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(Modifier.size(60.dp).clip(CircleShape).background(avatar), contentAlignment = Alignment.Center) {
            Text(big.take(1).uppercase(), color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold)
        }
        Text(
            big, color = Bv.Text, fontSize = 18.sp, fontWeight = FontWeight.Bold, lineHeight = 21.sp,
            maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
        )
        if (small.isNotEmpty()) {
            Text(small, color = Bv.TextMuted, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center)
        }
    }
}

/** Dashed last card. Caregivers add contacts on the portal; there is no in-app flow yet. */
@Composable
private fun AddContactCard() {
    val haptic = LocalHapticFeedback.current
    Column(
        Modifier.width(CardWidth).heightIn(min = CardMinHeight)
            .drawBehind {
                val w = 2.dp.toPx()
                drawRoundRect(
                    DashedBorder,
                    topLeft = Offset(w / 2, w / 2),
                    size = size.copy(width = size.width - w, height = size.height - w),
                    cornerRadius = CornerRadius(22.dp.toPx() - w / 2),
                    style = Stroke(w, pathEffect = PathEffect.dashPathEffect(floatArrayOf(6.dp.toPx(), 5.dp.toPx()))),
                )
            }
            .clip(CardShape)
            // TODO: open an "add contact" flow once one exists (today: caregiver portal only).
            .clickable(role = Role.Button) { haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
            .padding(start = 10.dp, end = 10.dp, top = 16.dp, bottom = 14.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterVertically),
    ) {
        Box(Modifier.size(60.dp).clip(CircleShape).background(Bv.GreenPale), contentAlignment = Alignment.Center) {
            PlusGlyph(Modifier.size(30.dp), Bv.GreenDark)
        }
        Text("Додај контакт", color = Bv.GreenDark, fontSize = 17.sp, fontWeight = FontWeight.Bold, lineHeight = 20.sp, textAlign = TextAlign.Center)
    }
}

@Composable
private fun PlusGlyph(modifier: Modifier, color: Color) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.1f
    drawLine(color, Offset(s / 2, s * 0.21f), Offset(s / 2, s * 0.79f), w, StrokeCap.Round)
    drawLine(color, Offset(s * 0.21f, s / 2), Offset(s * 0.79f, s / 2), w, StrokeCap.Round)
}

// ---------------------------------------------------------------- mic

/** Big mic with halo and label, centred in whatever height is left; shrinks on short screens. */
@Composable
private fun MicArea(onMic: () -> Unit, modifier: Modifier) {
    BoxWithConstraints(modifier, contentAlignment = Alignment.Center) {
        // Label (19 sp + 18 dp gap) takes about 44 dp; the halo adds 12/132 of the size on each side.
        val showLabel = maxHeight >= MicMin + 64.dp
        val room = maxHeight - (if (showLabel) 44.dp else 0.dp)
        val mic: Dp = min(MicMax, room / (1f + 24f / 132f)).coerceAtLeast(56.dp)
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            MicButton(mic, onMic)
            if (showLabel) {
                Spacer(Modifier.height(18.dp))
                Text("Допрете и зборувајте", color = Bv.GreenDark, fontSize = 19.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun MicButton(size: Dp, onClick: () -> Unit) {
    val haptic = LocalHapticFeedback.current
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    val halo = size * (12f / 132f)
    Box(
        Modifier.size(size + halo * 2).scale(if (pressed) 0.96f else 1f).clip(CircleShape).background(Bv.GreenPale)
            .clickable(interactionSource = source, indication = null, role = Role.Button) {
                haptic.performHapticFeedback(HapticFeedbackType.LongPress); onClick()
            }
            .semantics { contentDescription = "Зборувајте – почни снимање" },
        contentAlignment = Alignment.Center,
    ) {
        Box(Modifier.size(size).clip(CircleShape).background(Bv.GreenDark), contentAlignment = Alignment.Center) {
            MicGlyph(Modifier.size(size * (56f / 132f)))
        }
    }
}
