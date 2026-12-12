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
import mk.vnuche.home.HomeScreen
import mk.vnuche.home.HomeViewModel
import mk.vnuche.pairing.PairingScreen
import mk.vnuche.ui.VnucheTheme

class MainActivity : ComponentActivity() {
    private val vm: HomeViewModel by viewModels()

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // TODO(B5): replace with the caregiver setup wizard (roles, battery optimization, default launcher).
        val needed = buildList {
            add(Manifest.permission.RECORD_AUDIO)
            add(Manifest.permission.CALL_PHONE)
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
                    HomeScreen(
                        ui = ui,
                        onMic = vm::onMicTap,
                        onContact = vm::onContactTap,
                        onSos = vm::onSosTap,
                        onCancelCountdown = vm::cancelCountdown,
                    )
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        vm.onResume()
    }
}
