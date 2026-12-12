package mk.vnuche.chat

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.draw.scale
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.home.ChatAction
import mk.vnuche.home.ChatMessage
import mk.vnuche.home.HomeUi
import mk.vnuche.home.Phase
import mk.vnuche.ui.Bv
import mk.vnuche.ui.DotsGlyph
import mk.vnuche.ui.HelpButton
import mk.vnuche.ui.MicGlyph
import mk.vnuche.ui.OutlinePill
import mk.vnuche.ui.PillIcon
import mk.vnuche.ui.ScreenTitle
import mk.vnuche.ui.StopGlyph
import mk.vnuche.ui.TopBar
import mk.vnuche.ui.rememberNow

/** Light green caption on the user's bubbles ("Вие · гласовна 0:04"). */
private val CaptionOnGreen = Color(0xFFCDE7DA)

private val UserShape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp, bottomEnd = 6.dp, bottomStart = 22.dp)
private val AssistantShape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp, bottomEnd = 22.dp, bottomStart = 6.dp)

/**
 * Screen 4 · Разговор (design/baba-vero-dizajn/ekrani/Razgovor.dc.html): top bar, title with
 * "Заврши", the chat (user right in green, assistant left in white, newest at the bottom), and a big
 * mic plus HELP that stay at the bottom until the chat ends.
 */
@Composable
fun ChatScreen(ui: HomeUi, onMic: () -> Unit, onEnd: () -> Unit, onAction: (ChatAction) -> Unit, onSos: () -> Unit) {
    val thinking = ui.phase == Phase.THINKING
    // reverseLayout: item 0 sits at the bottom, so the chat opens on the newest message.
    val items = remember(ui.messages) { ui.messages.asReversed() }
    val listState = rememberLazyListState()
    LaunchedEffect(ui.messages.size, thinking) {
        if (ui.messages.isNotEmpty() || thinking) listState.animateScrollToItem(0)
    }

    Column(
        Modifier.fillMaxSize().background(Bv.Paper).safeDrawingPadding()
            .padding(start = Bv.ScreenPadding, top = Bv.ScreenPadding, end = Bv.ScreenPadding, bottom = 22.dp),
        verticalArrangement = Arrangement.spacedBy(Bv.Gap),
    ) {
        TopBar(rememberNow())
        ScreenTitle("Разговор") { OutlinePill("Заврши", PillIcon.CLOSE, onEnd) }

        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            state = listState,
            reverseLayout = true,
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(vertical = 2.dp),
        ) {
            if (thinking) item(key = "thinking") { ThinkingBubble() }
            items(items, key = { it.id }) { m ->
                if (m.fromUser) UserBubble(m) else AssistantBubble(m, onAction)
            }
        }

        Column(
            Modifier.fillMaxWidth().padding(top = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            BigMic(listening = ui.phase == Phase.LISTENING, level = ui.micLevel, onClick = onMic)
            HelpButton(onSos)
        }
    }
}

@Composable
private fun maxBubbleWidth(fraction: Float) =
    (LocalConfiguration.current.screenWidthDp * fraction).dp

@Composable
private fun UserBubble(m: ChatMessage) {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Column(
            Modifier.widthIn(max = maxBubbleWidth(0.82f)).clip(UserShape).background(Bv.GreenDark)
                .padding(horizontal = 16.dp, vertical = 12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(bottom = 4.dp)) {
                MicGlyph(Modifier.size(15.dp), CaptionOnGreen)
                Box(Modifier.size(6.dp))
                Text(caption(m.voiceSeconds), color = CaptionOnGreen, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
            }
            Text(m.text, color = Color.White, fontSize = 19.sp, lineHeight = 26.sp)
        }
    }
}

private fun caption(seconds: Int?): String =
    if (seconds == null) "Вие" else "Вие · гласовна %d:%02d".format(seconds / 60, seconds % 60)

@Composable
private fun AssistantRow(content: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.Bottom,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(Modifier.size(34.dp).clip(CircleShape).background(Bv.GreenPale), contentAlignment = Alignment.Center) {
            BubbleGlyph(Modifier.size(18.dp), Bv.GreenDark)
        }
        Box(Modifier.widthIn(max = maxBubbleWidth(0.86f) - 42.dp)) { content() }
    }
}

@Composable
private fun AssistantBubble(m: ChatMessage, onAction: (ChatAction) -> Unit) {
    AssistantRow {
        Column(
            Modifier.shadow(1.dp, AssistantShape).clip(AssistantShape).background(Bv.White)
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(m.text, color = Bv.Text, fontSize = 19.sp, lineHeight = 26.sp)
            m.action?.let { action -> ActionButton(action) { onAction(action) } }
        }
    }
}

@Composable
private fun ActionButton(action: ChatAction, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(RoundedCornerShape(14.dp)).background(Bv.Green)
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        when (action) {
            is ChatAction.Call -> {
                PhoneGlyph(Modifier.size(22.dp), Color.White)
                Box(Modifier.size(8.dp))
            }
        }
        Text(action.label, color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun ThinkingBubble() {
    val t by rememberInfiniteTransition(label = "dots").animateFloat(
        0f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Restart), label = "dots",
    )
    AssistantRow {
        Box(
            Modifier.shadow(1.dp, AssistantShape).clip(AssistantShape).background(Bv.White)
                .padding(horizontal = 20.dp, vertical = 14.dp)
                .semantics { contentDescription = "Размислувам" },
        ) {
            DotsGlyph(Modifier.size(width = 48.dp, height = 26.dp), t, Bv.GreenDark)
        }
    }
}

/**
 * 128 dp mic with a 12 dp GreenPale halo. It records in place (no recording screen): while
 * listening it shows "stop" (tap = send) and the halo follows the voice; otherwise the mic.
 */
@Composable
private fun BigMic(listening: Boolean, level: Float, onClick: () -> Unit) {
    val halo by animateFloatAsState(if (listening) 1f + 0.12f * level.coerceIn(0f, 1f) else 1f, label = "halo")
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(170.dp), contentAlignment = Alignment.Center) {
            Box(Modifier.size(152.dp).scale(halo).clip(CircleShape).background(if (listening) Bv.Green.copy(alpha = 0.25f) else Bv.GreenPale))
            Box(
                Modifier.size(128.dp).clip(CircleShape).background(Bv.GreenDark)
                    .clickable(role = Role.Button, onClick = onClick)
                    .semantics { contentDescription = if (listening) "Готово, испрати" else "Зборувајте – нова порака" },
                contentAlignment = Alignment.Center,
            ) {
                if (listening) StopGlyph(Modifier.size(54.dp)) else MicGlyph(Modifier.size(54.dp))
            }
        }
        if (listening) Text("Ве слушам… допрете за крај", color = Bv.GreenDark, fontSize = 17.sp, fontWeight = FontWeight.Bold)
    }
}

// ---------------------------------------------------------------- local outline glyphs

/** Speech bubble with a tail bottom-left (assistant avatar). */
@Composable
private fun BubbleGlyph(modifier: Modifier, color: Color) = Canvas(modifier) {
    val u = size.minDimension / 24f
    val p = Path().apply {
        moveTo(21 * u, 15 * u)
        quadraticTo(21 * u, 17 * u, 19 * u, 17 * u)
        lineTo(7 * u, 17 * u)
        lineTo(3 * u, 21 * u)
        lineTo(3 * u, 5 * u)
        quadraticTo(3 * u, 3 * u, 5 * u, 3 * u)
        lineTo(19 * u, 3 * u)
        quadraticTo(21 * u, 3 * u, 21 * u, 5 * u)
        close()
    }
    drawPath(p, color, style = Stroke(2.2f * u, cap = StrokeCap.Round, join = StrokeJoin.Round))
}

/** Classic handset: a quarter arc with an ear pad and a mouth pad. */
@Composable
private fun PhoneGlyph(modifier: Modifier, color: Color) = Canvas(modifier) {
    val s = size.minDimension
    val w = s * 0.12f
    drawArc(
        color, startAngle = 180f, sweepAngle = 90f, useCenter = false,
        topLeft = Offset(s * 0.16f, s * 0.16f), size = Size(s * 0.96f, s * 0.96f),
        style = Stroke(w, cap = StrokeCap.Round),
    )
    drawLine(color, Offset(s * 0.64f, s * 0.16f), Offset(s * 0.84f, s * 0.30f), w * 1.8f, StrokeCap.Round)
    drawLine(color, Offset(s * 0.16f, s * 0.64f), Offset(s * 0.30f, s * 0.84f), w * 1.8f, StrokeCap.Round)
}
