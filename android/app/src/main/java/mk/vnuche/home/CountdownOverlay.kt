package mk.vnuche.home

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.ui.VnucheBrushes
import mk.vnuche.ui.VnucheColors

/** Full-screen call / SOS countdown with a big "ОТКАЖИ". Drawn above every screen by MainActivity. */
@Composable
fun CountdownOverlay(cd: Countdown, onCancel: () -> Unit) {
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
