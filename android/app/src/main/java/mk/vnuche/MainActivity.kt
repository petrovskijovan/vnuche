package mk.vnuche

import android.Manifest
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.Modifier
import mk.vnuche.chat.ChatScreen
import mk.vnuche.home.CountdownOverlay
import mk.vnuche.home.HomeScreen
import mk.vnuche.home.Screen
import mk.vnuche.meds.MedsScreen
import mk.vnuche.voice.RecordingScreen
import mk.vnuche.home.HomeViewModel
import mk.vnuche.pairing.PairingScreen
import mk.vnuche.ui.VnucheTheme

/**
 * The launcher's only activity (HOME intent). Asks for runtime permissions on start and shows the
 * screen [HomeViewModel] selects, with the call / SOS countdown drawn above it. Back does nothing.
 */
class MainActivity : ComponentActivity() {
    private val vm: HomeViewModel by viewModels()

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // TODO(B5): replace with the caregiver setup wizard (roles, battery optimization, default launcher).
        val needed = buildList {
            add(Manifest.permission.RECORD_AUDIO)
            add(Manifest.permission.CALL_PHONE)
            add(Manifest.permission.READ_CONTACTS) // address book: call anyone by name (stays on the phone)
            add(Manifest.permission.READ_CALL_LOG) // most called people as tiles, "кој ме барал" (stays on the phone)
            add(Manifest.permission.SEND_SMS) // text messages, by voice only and after a spoken "да"
            if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
        }
        permissions.launch(needed.toTypedArray())

        setContent {
            VnucheTheme {
                val ui by vm.ui.collectAsStateWithLifecycle()
                BackHandler(enabled = true) { } // the launcher is home: Back does nothing
                if (!ui.paired) {
                    PairingScreen(error = ui.pairingError, onSubmit = vm::pair)
                } else {
                    Box(Modifier.fillMaxSize()) {
                        when (ui.screen) {
                            Screen.HOME -> HomeScreen(
                                ui = ui,
                                onMic = vm::onMicTap,
                                onMeds = vm::openMeds,
                                onContact = vm::onContactTap,
                                onSos = vm::onSosTap,
                            )
                            Screen.MEDS -> MedsScreen(ui = ui, onBack = vm::goHome, onTaken = vm::markTaken, onSos = vm::onSosTap)
                            Screen.RECORDING -> RecordingScreen(ui = ui, onDone = vm::onRecordingDone, onSos = vm::onSosTap)
                            Screen.CHAT -> ChatScreen(
                                ui = ui,
                                onMic = vm::onMicTap,
                                onEnd = vm::endChat,
                                onAction = vm::onChatAction,
                                onSos = vm::onSosTap,
                            )
                        }
                        // Call / SOS countdown stays above every screen.
                        ui.countdown?.let { CountdownOverlay(it, vm::cancelCountdown) }
                    }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        vm.onResume()
    }

    override fun onStart() {
        super.onStart()
        vm.setForeground(true)
    }

    override fun onStop() {
        vm.setForeground(false)
        super.onStop()
    }
}
