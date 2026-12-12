package mk.vnuche.home

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.fillMaxHeight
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import mk.vnuche.data.Contact
import mk.vnuche.ui.DotsGlyph
import mk.vnuche.ui.MicGlyph
import mk.vnuche.ui.PillGlyph
import mk.vnuche.ui.StopGlyph
import mk.vnuche.ui.VnucheBrushes
import mk.vnuche.ui.VnucheColors
import mk.vnuche.util.MkDate
import java.time.LocalDateTime

@Composable
fun HomeScreen(
    ui: HomeUi,
    onMic: () -> Unit,
    onContact: (Contact) -> Unit,
    onSos: () -> Unit,
    onCancelCountdown: () -> Unit,
) {
    val now by produceState(LocalDateTime.now()) {
        while (true) { value = LocalDateTime.now(); delay(1_000) }
    }
    val haptic = LocalHapticFeedback.current
    fun tap(action: () -> Unit) = { haptic.performHapticFeedback(HapticFeedbackType.LongPress); action() }

    Box(Modifier.fillMaxSize().background(VnucheBrushes.Screen)) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 18.dp, vertical = 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // Top part scrolls on small screens; mic and SOS below always stay visible.
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
                HeroCard(now, ui.addressAs)

                ui.nextReminder?.let {
                    Spacer(Modifier.height(12.dp))
                    ReminderCard(it)
                }

                if (ui.contacts.isNotEmpty()) {
                    SectionLabel("Семејство")
                    ContactTiles(ui.contacts.take(6), onContact = { c -> tap { onContact(c) }() })
                }
                Spacer(Modifier.height(8.dp))
            }

            StatusBubble(ui)
            Spacer(Modifier.height(2.dp))
            MicButton(ui.phase, tap(onMic))
            Spacer(Modifier.height(4.dp))
            SosButton(tap(onSos))
        }

        // Keep the last value while the exit animation runs.
        val lastCountdown = remember { mutableStateOf<Countdown?>(null) }
        ui.countdown?.let { lastCountdown.value = it }
        AnimatedVisibility(
            visible = ui.countdown != null,
            enter = fadeIn(tween(200)) + scaleIn(initialScale = 0.96f),
            exit = fadeOut(tween(200)),
        ) {
            lastCountdown.value?.let { CountdownOverlay(it, onCancelCountdown) }
        }
    }
}

@Composable
private fun HeroCard(now: LocalDateTime, addressAs: String?) {
    val shape = RoundedCornerShape(28.dp)
    Box(
        Modifier.fillMaxWidth()
            .shadow(14.dp, shape, ambientColor = VnucheColors.Shadow, spotColor = VnucheColors.Shadow)
            .clip(shape).background(VnucheBrushes.Hero),
    ) {
        // Soft light circles for depth.
        Canvas(Modifier.matchParentSize()) {
            drawCircle(Color.White.copy(alpha = 0.07f), radius = size.height * 0.9f,
                center = androidx.compose.ui.geometry.Offset(size.width * 0.95f, -size.height * 0.1f))
            drawCircle(Color.White.copy(alpha = 0.05f), radius = size.height * 0.55f,
                center = androidx.compose.ui.geometry.Offset(size.width * 0.05f, size.height * 1.1f))
        }
        Column(Modifier.padding(horizontal = 22.dp, vertical = 14.dp)) {
            Text(
                MkDate.clock(now.toLocalTime()), fontSize = 64.sp, lineHeight = 66.sp,
                fontWeight = FontWeight.Black, color = Color.White, letterSpacing = (-1).sp,
            )
            Text(
                MkDate.longDate(now.toLocalDate()), fontSize = 24.sp,
                color = Color.White.copy(alpha = 0.92f), fontWeight = FontWeight.Medium,
            )
            Spacer(Modifier.height(8.dp))
            Text(
                MkDate.greeting(now, addressAs), fontSize = 22.sp, color = Color.White,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.clip(RoundedCornerShape(50))
                    .background(Color.White.copy(alpha = 0.16f))
                    .padding(horizontal = 14.dp, vertical = 6.dp),
            )
        }
    }
}

@Composable
private fun ReminderCard(text: String) {
    val shape = RoundedCornerShape(22.dp)
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth()
            .shadow(6.dp, shape, ambientColor = VnucheColors.Amber, spotColor = VnucheColors.Amber)
            .clip(shape).background(VnucheColors.AmberTint)
            .border(1.5.dp, VnucheColors.Amber.copy(alpha = 0.5f), shape)
            .padding(12.dp),
    ) {
        Box(
            Modifier.size(48.dp).clip(CircleShape).background(VnucheColors.Amber),
            contentAlignment = Alignment.Center,
        ) { PillGlyph(Modifier.size(30.dp)) }
        Spacer(Modifier.width(12.dp))
        Text(text, fontSize = 21.sp, color = VnucheColors.Ink, fontWeight = FontWeight.SemiBold, lineHeight = 26.sp)
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(
        text.uppercase(), fontSize = 15.sp, fontWeight = FontWeight.Bold, letterSpacing = 2.sp,
        color = VnucheColors.Muted,
        modifier = Modifier.fillMaxWidth().padding(start = 6.dp, top = 16.dp, bottom = 8.dp),
    )
}

@Composable
private fun ContactTiles(contacts: List<Contact>, onContact: (Contact) -> Unit) {
    // Up to 4 contacts fit in one row; more go in rows of 3.
    val perRow = if (contacts.size <= 4) contacts.size.coerceAtLeast(3) else 3
    val gap = if (perRow == 4) 8.dp else 12.dp
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        contacts.chunked(perRow).forEach { row ->
            Row(
                horizontalArrangement = Arrangement.spacedBy(gap),
                modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Max),
            ) {
                row.forEach { c ->
                    ContactTile(c, contacts.indexOf(c), Modifier.weight(1f).fillMaxHeight()) { onContact(c) }
                }
                repeat(perRow - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

@Composable
private fun ContactTile(c: Contact, index: Int, modifier: Modifier, onClick: () -> Unit) {
    val shape = RoundedCornerShape(24.dp)
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed) 0.94f else 1f, label = "tile")
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = modifier.scale(scale)
            .shadow(8.dp, shape, ambientColor = VnucheColors.Shadow.copy(alpha = 0.4f),
                spotColor = VnucheColors.Shadow.copy(alpha = 0.4f))
            .clip(shape).background(VnucheColors.Card)
            .clickable(interaction, indication = null, onClick = onClick)
            .padding(vertical = 10.dp, horizontal = 6.dp)
            .semantics { contentDescription = "Јави се на ${c.displayName}" },
    ) {
        // TODO(B2): family photo from photo_path (Supabase Storage); initials until then.
        Box(contentAlignment = Alignment.Center) {
            Box(
                Modifier.size(56.dp).clip(CircleShape).background(VnucheBrushes.avatar(index))
                    .border(3.dp, Color.White, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                Text(c.nickname.take(1).uppercase(), fontSize = 26.sp, color = Color.White, fontWeight = FontWeight.Bold)
            }
            if (c.isEmergency) {
                Box(
                    Modifier.align(Alignment.TopEnd).size(18.dp).clip(CircleShape).background(Color.White)
                        .padding(3.dp).clip(CircleShape).background(VnucheColors.Red),
                )
            }
        }
        // Shrinks long names ("докторката") instead of breaking them mid-word.
        BasicText(
            c.nickname, maxLines = 1,
            autoSize = TextAutoSize.StepBased(minFontSize = 12.sp, maxFontSize = 18.sp),
            style = TextStyle(fontWeight = FontWeight.Bold, color = VnucheColors.Ink, textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
        )
        c.label?.let {
            BasicText(
                it, maxLines = 1,
                autoSize = TextAutoSize.StepBased(minFontSize = 11.sp, maxFontSize = 15.sp),
                style = TextStyle(color = VnucheColors.Muted, textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@Composable
private fun StatusBubble(ui: HomeUi) {
    val status = when {
        ui.phase == Phase.LISTENING -> "Ве слушам…"
        ui.phase == Phase.THINKING -> "Размислувам…"
        ui.said.isNotBlank() -> ui.said
        else -> ""
    }
    AnimatedContent(
        targetState = status,
        transitionSpec = { (fadeIn(tween(250)) + slideInVertically { it / 4 }) togetherWith fadeOut(tween(150)) },
        label = "status",
    ) { text ->
        if (text.isBlank()) {
            Text(
                "Притиснете и зборувајте", fontSize = 20.sp, color = VnucheColors.Muted,
                textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth().padding(bottom = 4.dp),
            )
        } else {
            val shape = RoundedCornerShape(22.dp)
            Text(
                text, fontSize = 22.sp, lineHeight = 28.sp, textAlign = TextAlign.Center, color = VnucheColors.Ink,
                fontWeight = FontWeight.Medium, maxLines = 4, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.fillMaxWidth().clip(shape).background(VnucheColors.GreenTint)
                    .padding(horizontal = 18.dp, vertical = 12.dp),
            )
        }
    }
}

@Composable
private fun MicButton(phase: Phase, onClick: () -> Unit) {
    val (inner, outer) = when (phase) {
        Phase.IDLE -> VnucheColors.GreenLight to VnucheColors.GreenDeep
        // Blue, not red: red is reserved for SOS.
        Phase.LISTENING -> Color(0xFF4C8DE0) to Color(0xFF16467F)
        Phase.THINKING -> Color(0xFF6E7D77) to VnucheColors.Slate
        Phase.SPEAKING -> VnucheColors.GreenLight to VnucheColors.GreenDeep
    }
    val innerC by animateColorAsState(inner, tween(300), label = "inner")
    val outerC by animateColorAsState(outer, tween(300), label = "outer")
    val label = when (phase) {
        Phase.IDLE -> "Зборувајте"
        Phase.LISTENING -> "Готово"
        Phase.THINKING -> ""
        Phase.SPEAKING -> "Стоп"
    }

    val loop = rememberInfiniteTransition(label = "mic")
    val breathe by loop.animateFloat(
        1f, 1.035f, infiniteRepeatable(tween(1600, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "breathe",
    )
    val ripple by loop.animateFloat(0f, 1f, infiniteRepeatable(tween(1600, easing = LinearEasing)), label = "ripple")
    val spin by loop.animateFloat(0f, 360f, infiniteRepeatable(tween(1100, easing = LinearEasing)), label = "spin")
    val dots by loop.animateFloat(0f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing)), label = "dots")

    val buttonSize: Dp = 150.dp
    Box(Modifier.size(186.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            val base = buttonSize.toPx() / 2
            when (phase) {
                Phase.LISTENING, Phase.SPEAKING -> for (i in 0..1) {
                    val t = (ripple + i * 0.5f) % 1f
                    drawCircle(outerC.copy(alpha = 0.35f * (1 - t)), radius = base + t * (size.minDimension / 2 - base))
                }
                Phase.THINKING -> drawArc(
                    VnucheColors.Green, startAngle = spin, sweepAngle = 100f, useCenter = false,
                    topLeft = androidx.compose.ui.geometry.Offset(size.width / 2 - base - 12.dp.toPx(),
                        size.height / 2 - base - 12.dp.toPx()),
                    size = androidx.compose.ui.geometry.Size((base + 12.dp.toPx()) * 2, (base + 12.dp.toPx()) * 2),
                    style = Stroke(6.dp.toPx(), cap = StrokeCap.Round),
                )
                Phase.IDLE -> drawCircle(outerC.copy(alpha = 0.10f), radius = base * 1.12f * breathe)
            }
        }
        val interaction = remember { MutableInteractionSource() }
        val pressed by interaction.collectIsPressedAsState()
        val press by animateFloatAsState(if (pressed) 0.93f else 1f, label = "press")
        Box(
            Modifier.size(buttonSize).scale(press * if (phase == Phase.IDLE) breathe else 1f)
                .shadow(18.dp, CircleShape, ambientColor = outerC, spotColor = outerC)
                .clip(CircleShape)
                .background(Brush.radialGradient(listOf(innerC, outerC)))
                .border(4.dp, Color.White.copy(alpha = 0.25f), CircleShape)
                .clickable(interaction, indication = null, onClick = onClick)
                .semantics { contentDescription = label.ifEmpty { "Размислувам" } },
            contentAlignment = Alignment.Center,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                when (phase) {
                    Phase.IDLE -> MicGlyph(Modifier.size(50.dp))
                    Phase.LISTENING, Phase.SPEAKING -> StopGlyph(Modifier.size(44.dp))
                    Phase.THINKING -> DotsGlyph(Modifier.size(64.dp), dots)
                }
                if (label.isNotEmpty()) {
                    Text(label, fontSize = 20.sp, color = Color.White, fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(top = 6.dp))
                }
            }
        }
    }
}

@Composable
private fun SosButton(onClick: () -> Unit) {
    val shape = RoundedCornerShape(24.dp)
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val press by animateFloatAsState(if (pressed) 0.97f else 1f, label = "sos")
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
        modifier = Modifier.fillMaxWidth().height(68.dp).scale(press)
            .shadow(12.dp, shape, ambientColor = VnucheColors.Red, spotColor = VnucheColors.Red)
            .clip(shape).background(VnucheBrushes.Sos)
            .clickable(interaction, indication = null, onClick = onClick)
            .semantics { contentDescription = "Помош, итен повик" },
    ) {
        Box(
            Modifier.size(38.dp).clip(CircleShape).background(Color.White),
            contentAlignment = Alignment.Center,
        ) { Text("!", fontSize = 26.sp, fontWeight = FontWeight.Black, color = VnucheColors.Red) }
        Spacer(Modifier.width(14.dp))
        Text("ПОМОШ", fontSize = 28.sp, fontWeight = FontWeight.Black, color = Color.White, letterSpacing = 3.sp)
    }
}

@Composable
private fun CountdownOverlay(cd: Countdown, onCancel: () -> Unit) {
    val total = if (cd.isSos) 5f else 3f
    val progress by animateFloatAsState(cd.secondsLeft / total, tween(900, easing = LinearEasing), label = "cd")
    val bg = if (cd.isSos) VnucheBrushes.Sos else VnucheBrushes.Hero
    Box(
        Modifier.fillMaxSize().background(bg).clickable(enabled = false) {},
        contentAlignment = Alignment.Center,
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.safeDrawingPadding().padding(24.dp),
        ) {
            Text(
                if (cd.isSos) "Викам помош" else "Се јавувам на", fontSize = 28.sp,
                color = Color.White.copy(alpha = 0.9f), textAlign = TextAlign.Center,
            )
            Text(
                cd.label, fontSize = 36.sp, lineHeight = 42.sp, color = Color.White, fontWeight = FontWeight.Bold,
                textAlign = TextAlign.Center, modifier = Modifier.padding(top = 4.dp),
            )
            Spacer(Modifier.height(28.dp))
            Box(Modifier.size(240.dp), contentAlignment = Alignment.Center) {
                Canvas(Modifier.matchParentSize()) {
                    val sw = 14.dp.toPx()
                    val inset = sw / 2
                    val arcSize = androidx.compose.ui.geometry.Size(size.width - sw, size.height - sw)
                    val tl = androidx.compose.ui.geometry.Offset(inset, inset)
                    drawArc(Color.White.copy(alpha = 0.2f), 0f, 360f, false, tl, arcSize, style = Stroke(sw))
                    drawArc(Color.White, -90f, 360f * progress, false, tl, arcSize,
                        style = Stroke(sw, cap = StrokeCap.Round))
                }
                Text("${cd.secondsLeft}", fontSize = 120.sp, color = Color.White, fontWeight = FontWeight.Black)
            }
            Spacer(Modifier.height(36.dp))
            val shape = RoundedCornerShape(24.dp)
            Box(
                Modifier.fillMaxWidth().height(84.dp)
                    .shadow(16.dp, shape).clip(shape).background(Color.White)
                    .clickable(onClick = onCancel)
                    .semantics { contentDescription = "Откажи" },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "ОТКАЖИ", fontSize = 30.sp, fontWeight = FontWeight.Black, letterSpacing = 3.sp,
                    color = if (cd.isSos) VnucheColors.Red else VnucheColors.GreenDeep,
                )
            }
        }
    }
}
