package mk.vnuche.home

import android.Manifest
import android.app.Application
import android.app.KeyguardManager
import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.floatOrNull
import mk.vnuche.BuildConfig
import mk.vnuche.container
import mk.vnuche.data.Contact
import mk.vnuche.data.Medication
import mk.vnuche.data.VoiceAction
import mk.vnuche.data.VoiceResponse
import mk.vnuche.voice.Earcon
import mk.vnuche.voice.FastPath
import mk.vnuche.voice.VoiceRecorder
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

enum class Phase { IDLE, LISTENING, THINKING, SPEAKING }

data class Countdown(val label: String, val secondsLeft: Int, val isSos: Boolean)

data class HomeUi(
    val paired: Boolean,
    val phase: Phase = Phase.IDLE,
    val addressAs: String? = null,
    val contacts: List<Contact> = emptyList(),
    val nextReminder: String? = null,
    val heard: String = "",
    val said: String = "",
    val countdown: Countdown? = null,
    val pairingError: String? = null,
)

/** A question the phone asked and is waiting on a yes/no answer for. */
private sealed interface Pending {
    /** Several contacts match; asking about [options].first(). */
    data class ChooseContact(val options: List<Contact>) : Pending
}

class HomeViewModel(app: Application) : AndroidViewModel(app) {
    private val ctx: Context get() = getApplication()
    private val c = ctx.container
    private val recorder = VoiceRecorder()

    private val _ui = MutableStateFlow(HomeUi(paired = c.prefs.isPaired))
    val ui: StateFlow<HomeUi> = _ui.asStateFlow()

    private var turnJob: Job? = null
    private var countdownJob: Job? = null
    private var pending: Pending? = null

    init {
        if (c.prefs.isPaired) loadConfig()
    }

    fun onResume() {
        if (_ui.value.paired) loadConfig()
    }

    // ------------------------------------------------------------------ pairing (B4)

    fun pair(code: String) = viewModelScope.launch {
        _ui.update { it.copy(pairingError = null) }
        runCatching { c.api.pair(code.trim()) }
            .onSuccess { res ->
                c.prefs.deviceToken = res.deviceToken
                _ui.update { it.copy(paired = true) }
                loadConfig()
            }
            .onFailure { _ui.update { it.copy(pairingError = "Кодот не важи. Побарајте нов код.") } }
    }

    // ------------------------------------------------------------------ config (B6)

    private fun loadConfig() = viewModelScope.launch {
        runCatching { c.api.deviceConfig() }.onSuccess { cfg ->
            (cfg.senior.settings["tts_rate"] as? JsonPrimitive)?.floatOrNull?.let { c.speaker.rate = it }
            _ui.update {
                it.copy(
                    addressAs = cfg.senior.addressAs,
                    contacts = cfg.contacts,
                    nextReminder = nextReminder(cfg.medications, LocalDateTime.now()),
                )
            }
        }
        // TODO(B6): cache config in Room so photo tiles work offline after a restart.
    }

    // ------------------------------------------------------------------ mic button

    fun onMicTap() {
        if (_ui.value.countdown != null) { cancelCountdown(); return }
        when (_ui.value.phase) {
            Phase.SPEAKING -> c.speaker.stop()
            Phase.LISTENING -> recorder.stop()
            Phase.THINKING -> Unit
            Phase.IDLE -> startTurn()
        }
    }

    private fun startTurn() {
        if (turnJob?.isActive == true) return
        turnJob = viewModelScope.launch {
            if (!hasPermission(Manifest.permission.RECORD_AUDIO)) {
                say("Дозволете го микрофонот во поставките.")
                return@launch
            }
            setPhase(Phase.LISTENING)
            Earcon.start()
            val wav = withContext(Dispatchers.IO) { recorder.record() }
            Earcon.stop()
            if (wav == null) {
                say("Не Ве слушнав. Притиснете го копчето и зборувајте.")
                return@launch
            }
            setPhase(Phase.THINKING)
            val resp = try {
                c.api.voice(wav, null, deviceUnlocked())
            } catch (e: Exception) {
                say("Немам врска со интернет. Притиснете ја сликата за да се јавите.")
                return@launch
            }
            _ui.update { it.copy(heard = resp.transcript) }
            handle(resp)
        }
    }

    private suspend fun handle(resp: VoiceResponse) {
        val local = FastPath.match(resp.transcript)

        pending?.let { p ->
            pending = null
            if (local == FastPath.Reply.YES || local == FastPath.Reply.NO) {
                answerPending(p, yes = local == FastPath.Reply.YES)
                return
            }
        }
        when (local) {
            FastPath.Reply.STOP -> { say("Добро."); return }
            FastPath.Reply.REPEAT -> { say(_ui.value.said); return }
            FastPath.Reply.SLOWER -> {
                c.speaker.rate = (c.speaker.rate - 0.1f).coerceAtLeast(0.5f)
                say("Добро, ќе зборувам побавно.")
                return
            }
            else -> Unit
        }
        val action = resp.action
        if (action != null) execute(action) else say(resp.say)
    }

    // ------------------------------------------------------------------ actions (B12)

    private suspend fun execute(action: VoiceAction) {
        when (action.type) {
            "emergency" -> startSos(critical = action.arg("severity") == "critical")
            "call_contact" -> {
                val spoken = action.arg("nickname").orEmpty()
                val matches = PhoneActions.resolve(spoken, _ui.value.contacts)
                when (matches.size) {
                    0 -> say("Не најдов контакт „$spoken“.")
                    1 -> callWithCountdown(matches.first())
                    else -> askAbout(matches)
                }
            }
            // TODO(B14) send_sms, TODO(B15) read_messages, TODO(B18) set_reminder
            else -> say("Тоа уште не го знам да го направам.")
        }
    }

    private suspend fun askAbout(options: List<Contact>) {
        pending = Pending.ChooseContact(options)
        say("Мислите на ${options.first().displayName}?")
        // Listen for the yes/no answer as soon as the current turn finishes.
        val current = currentCoroutineContext()[Job]
        viewModelScope.launch { current?.join(); startTurn() }
    }

    private suspend fun answerPending(p: Pending, yes: Boolean) {
        when (p) {
            is Pending.ChooseContact -> when {
                yes -> callWithCountdown(p.options.first())
                p.options.size > 1 -> askAbout(p.options.drop(1))
                else -> say("Добро, откажано.")
            }
        }
    }

    /** Photo tiles call directly: works offline, no voice needed. */
    fun onContactTap(contact: Contact) {
        viewModelScope.launch { callWithCountdown(contact) }
    }

    private fun callWithCountdown(contact: Contact) {
        countdownJob?.cancel()
        countdownJob = viewModelScope.launch {
            launch { c.speaker.speak("Се јавувам на ${contact.displayName}.") }
            for (s in 3 downTo 1) {
                _ui.update { it.copy(countdown = Countdown(contact.displayName, s, isSos = false)) }
                delay(1000)
            }
            _ui.update { it.copy(countdown = null) }
            PhoneActions.call(ctx, contact.phone)
        }
    }

    // ------------------------------------------------------------------ SOS (B16)

    fun onSosTap() = startSos(critical = false)

    /**
     * Spoken 5 s countdown, cancellable. Then: critical -> emergency number directly;
     * urgent -> first emergency contact.
     * TODO(B16): POST /sos with GPS, call contacts in order, detect no answer, then 194.
     */
    private fun startSos(critical: Boolean) {
        countdownJob?.cancel()
        countdownJob = viewModelScope.launch {
            val who = if (critical) "Брзата помош" else "Вашите блиски"
            launch { c.speaker.speak("За 5 секунди ги викам $who. Притиснете откажи ако не треба.") }
            for (s in 5 downTo 1) {
                _ui.update { it.copy(countdown = Countdown(who, s, isSos = true)) }
                delay(1000)
            }
            _ui.update { it.copy(countdown = null) }
            val firstContact = _ui.value.contacts.filter { it.isEmergency }.minByOrNull { it.emergencyOrder ?: 99 }
            when {
                critical || firstContact == null -> dialEmergency()
                else -> PhoneActions.call(ctx, firstContact.phone)
            }
        }
    }

    private suspend fun dialEmergency() {
        val number = BuildConfig.EMERGENCY_NUMBER
        if (number.isEmpty()) {
            say("Тест режим: тука би се јавил на 194.") // debug builds never dial 194
        } else {
            PhoneActions.call(ctx, number)
        }
    }

    fun cancelCountdown() {
        countdownJob?.cancel()
        c.speaker.stop()
        _ui.update { it.copy(countdown = null) }
        viewModelScope.launch { say("Откажано.") }
    }

    // ------------------------------------------------------------------ helpers

    private suspend fun say(text: String) {
        _ui.update { it.copy(said = text, phase = Phase.SPEAKING) }
        c.speaker.speak(text, useServerVoice = true)
        setPhase(Phase.IDLE)
    }

    private fun setPhase(p: Phase) = _ui.update { it.copy(phase = p) }

    private fun hasPermission(p: String) =
        ContextCompat.checkSelfPermission(ctx, p) == PackageManager.PERMISSION_GRANTED

    /** Health answers are refused by the backend while locked (B20). */
    private fun deviceUnlocked(): Boolean =
        !(ctx.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager).isDeviceLocked

    companion object {
        /** "Во 20:00: Метформин (за шеќер)" — next dose today, else the first one tomorrow. */
        fun nextReminder(meds: List<Medication>, now: LocalDateTime): String? {
            fun dosesOn(day: LocalDate) = meds
                .filter { m -> m.days == null || day.dayOfWeek.value in m.days }
                .flatMap { m -> m.times.mapNotNull { t -> runCatching { LocalTime.parse(t) }.getOrNull()?.let { it to m } } }
            val today = dosesOn(now.toLocalDate()).filter { it.first.isAfter(now.toLocalTime()) }.minByOrNull { it.first }
            val (time, med) = today ?: dosesOn(now.toLocalDate().plusDays(1)).minByOrNull { it.first } ?: return null
            val purpose = med.purpose?.let { " ($it)" }.orEmpty()
            val prefix = if (today != null) "Во" else "Утре во"
            return "$prefix ${"%02d:%02d".format(time.hour, time.minute)}: ${med.name}$purpose"
        }
    }
}
