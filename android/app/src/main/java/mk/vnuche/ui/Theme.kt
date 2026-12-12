package mk.vnuche.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

/**
 * First-design palette, still used by the pairing screen, the countdown overlay and the Material
 * theme. Screens of the redesign use [Bv]. Red stays reserved for SOS.
 */
object VnucheColors {
    val Background = Color(0xFFFBF8F3)
    val BackgroundLow = Color(0xFFF2ECE2)
    val Ink = Color(0xFF17201C)
    val Muted = Color(0xFF5B6560)
    val Card = Color(0xFFFFFFFF)

    val Green = Color(0xFF13734F)
    val GreenDeep = Color(0xFF0B4A35)
    val GreenLight = Color(0xFF2FA374)

    val Red = Color(0xFFC62828)
    val RedDeep = Color(0xFF8E1616)
    val RedLight = Color(0xFFE5483F)

    val Shadow = Color(0xFF0B4A35)
}

/** Design tokens from design/baba-vero-dizajn/UPATSTVO-ZA-AGENT.md (section 3). New screens use these. */
object Bv {
    val GreenDark = Color(0xFF0F5B3E)   // top bar, mic, main buttons, user's chat bubbles
    val Green = Color(0xFF1E7A55)       // call, "taken"
    val GreenPale = Color(0xFFDCEADF)   // halo around the mic, icon backgrounds
    val OnGreenMuted = Color(0xFFE3F1EA) // date text on the top bar
    val Paper = Color(0xFFF5F2EA)       // screen background
    val White = Color(0xFFFFFFFF)       // cards, assistant bubbles
    val Text = Color(0xFF1B2A22)
    val TextMuted = Color(0xFF4A5A51)
    val Amber = Color(0xFFE9A21C)
    val AmberBorder = Color(0xFFE9B54A)
    val AmberBg = Color(0xFFFFF4DC)
    val AmberText = Color(0xFF7A4F00)
    val AmberTextDark = Color(0xFF3B2A00)
    val Red = Color(0xFFC62828)         // HELP; also the border of a late dose (user's choice)
    val LateBg = Color(0xFFFDECEC)      // late dose card / reminder background
    val LateText = Color(0xFF8E1616)    // late dose text, ~8:1 on LateBg

    val ScreenPadding = 18.dp
    val Gap = 14.dp
}

/** Gradients of the first design ([VnucheColors]): screen background, green hero, red SOS. */
object VnucheBrushes {
    val Screen = Brush.verticalGradient(listOf(VnucheColors.Background, VnucheColors.BackgroundLow))
    val Hero = Brush.linearGradient(listOf(VnucheColors.GreenDeep, VnucheColors.Green, VnucheColors.GreenLight))
    val Sos = Brush.horizontalGradient(listOf(VnucheColors.RedDeep, VnucheColors.Red, VnucheColors.RedLight))
    fun radial(inner: Color, outer: Color) = Brush.radialGradient(listOf(inner, outer))
}

/** High contrast, light only: seniors with weak eyesight read dark-on-light best. */
@Composable
fun VnucheTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = VnucheColors.Green,
            onPrimary = Color.White,
            background = VnucheColors.Background,
            onBackground = VnucheColors.Ink,
            surface = VnucheColors.Card,
            onSurface = VnucheColors.Ink,
            error = VnucheColors.Red,
        ),
        content = content,
    )
}
