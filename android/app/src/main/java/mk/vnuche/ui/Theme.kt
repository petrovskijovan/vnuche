package mk.vnuche.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color

object VnucheColors {
    val Background = Color(0xFFFBF8F3)
    val BackgroundLow = Color(0xFFF2ECE2)
    val Ink = Color(0xFF17201C)
    val Muted = Color(0xFF5B6560)
    val Card = Color(0xFFFFFFFF)

    val Green = Color(0xFF13734F)
    val GreenDeep = Color(0xFF0B4A35)
    val GreenLight = Color(0xFF2FA374)
    val GreenTint = Color(0xFFE3F2EA)

    val Red = Color(0xFFC62828)
    val RedDeep = Color(0xFF8E1616)
    val RedLight = Color(0xFFE5483F)

    val Amber = Color(0xFFF2A93B)
    val AmberTint = Color(0xFFFFF3DF)

    val Slate = Color(0xFF3A4A44)
    val Shadow = Color(0xFF0B4A35)

    /** Avatar colours, picked per contact so tiles are easy to tell apart. */
    val Avatars = listOf(
        Color(0xFF13734F) to Color(0xFF2FA374),
        Color(0xFF1F5FA8) to Color(0xFF4C8DE0),
        Color(0xFF9A4D9F) to Color(0xFFC77DCC),
        Color(0xFFC2611F) to Color(0xFFEB8F4A),
        Color(0xFF00807A) to Color(0xFF2DB3AC),
        Color(0xFF4A4FB0) to Color(0xFF7A7FE0),
    )
}

object VnucheBrushes {
    val Screen = Brush.verticalGradient(listOf(VnucheColors.Background, VnucheColors.BackgroundLow))
    val Hero = Brush.linearGradient(listOf(VnucheColors.GreenDeep, VnucheColors.Green, VnucheColors.GreenLight))
    val Sos = Brush.horizontalGradient(listOf(VnucheColors.RedDeep, VnucheColors.Red, VnucheColors.RedLight))
    fun radial(inner: Color, outer: Color) = Brush.radialGradient(listOf(inner, outer))
    fun avatar(index: Int): Brush {
        val (a, b) = VnucheColors.Avatars[Math.floorMod(index, VnucheColors.Avatars.size)]
        return Brush.linearGradient(listOf(b, a))
    }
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
