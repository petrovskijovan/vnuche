package mk.vnuche.pairing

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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.InputTransformation
import androidx.compose.foundation.text.input.TextFieldLineLimits
import androidx.compose.foundation.text.input.maxLengthTrim
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.foundation.text.input.then
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import mk.vnuche.ui.MicGlyph
import mk.vnuche.ui.VnucheBrushes
import mk.vnuche.ui.VnucheColors

/**
 * First launch: the caregiver types the 6-digit code shown in the family web app.
 * TODO(B4): add QR scanning (CameraX + ML Kit) next to the code field.
 */
@Composable
fun PairingScreen(error: String?, onSubmit: (String) -> Unit) {
    val state = rememberTextFieldState()
    val code = state.text.toString()
    Column(
        Modifier.fillMaxSize().background(VnucheBrushes.Screen).safeDrawingPadding().padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(20.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier.size(112.dp).shadow(16.dp, CircleShape, spotColor = VnucheColors.Shadow)
                .clip(CircleShape).background(VnucheBrushes.Hero),
            contentAlignment = Alignment.Center,
        ) { MicGlyph(Modifier.size(52.dp)) }
        Text("Внуче", fontSize = 46.sp, fontWeight = FontWeight.Black, color = VnucheColors.Ink)
        Text(
            "Внесете го кодот од апликацијата за семејство.",
            fontSize = 22.sp, lineHeight = 28.sp, textAlign = TextAlign.Center, color = VnucheColors.Muted,
        )

        // Six separate digit boxes over one hidden text field.
        BasicTextField(
            state = state,
            inputTransformation = InputTransformation { if (!asCharSequence().all(Char::isDigit)) revertAllChanges() }
                .then(InputTransformation.maxLengthTrim(6)),
            lineLimits = TextFieldLineLimits.SingleLine,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
            decorator = {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    repeat(6) { i ->
                        val filled = i < code.length
                        val active = i == code.length
                        val shape = RoundedCornerShape(16.dp)
                        Box(
                            Modifier.weight(1f).height(72.dp).shadow(if (active) 8.dp else 3.dp, shape)
                                .clip(shape).background(VnucheColors.Card)
                                .border(
                                    if (active) 3.dp else 1.5.dp,
                                    if (active || filled) VnucheColors.Green else Color(0xFFD6D2CA), shape,
                                ),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                code.getOrNull(i)?.toString().orEmpty(), fontSize = 34.sp,
                                fontWeight = FontWeight.Bold, color = VnucheColors.Ink,
                            )
                        }
                    }
                }
            },
            modifier = Modifier.fillMaxWidth(),
        )

        error?.let { Text(it, color = VnucheColors.Red, fontSize = 20.sp, textAlign = TextAlign.Center) }
        Spacer(Modifier.height(4.dp))
        val enabled = code.length == 6
        val shape = RoundedCornerShape(24.dp)
        Box(
            Modifier.fillMaxWidth().height(76.dp)
                .shadow(if (enabled) 12.dp else 0.dp, shape, spotColor = VnucheColors.Shadow)
                .clip(shape)
                .background(if (enabled) VnucheBrushes.Hero else VnucheBrushes.radial(Color(0xFFCFCAC0), Color(0xFFCFCAC0)))
                .clickable(enabled = enabled) { onSubmit(code) },
            contentAlignment = Alignment.Center,
        ) { Text("Поврзи", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Color.White) }
    }
}
