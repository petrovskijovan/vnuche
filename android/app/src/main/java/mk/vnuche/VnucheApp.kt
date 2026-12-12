package mk.vnuche

import android.app.Application
import android.content.Context
import mk.vnuche.data.ApiClient
import mk.vnuche.data.DoseStore
import mk.vnuche.data.SecurePrefs
import mk.vnuche.voice.Speaker

class VnucheApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
    }
}

/** Manual dependency container (no DI framework). One instance per process. */
class AppContainer(context: Context) {
    val prefs = SecurePrefs(context)
    val api = ApiClient(BuildConfig.API_BASE_URL) { prefs.deviceToken }
    val speaker = Speaker(context, serverVoice = api::tts)
    val doses = DoseStore(context)
}

val Context.container: AppContainer
    get() = (applicationContext as VnucheApp).container
