package mk.vnuche.home

import android.Manifest
import android.app.Application
import android.app.KeyguardManager
import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import android.os.SystemClock
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.floatOrNull
import mk.vnuche.BuildConfig
import mk.vnuche.container
import mk.vnuche.data.Contact
import mk.vnuche.data.DoseSlot
import mk.vnuche.data.HistoryItem
import mk.vnuche.data.Doses
import mk.vnuche.data.Medication
import mk.vnuche.data.PhoneContacts
import mk.vnuche.data.VitalsAlert
import mk.vnuche.data.VoiceAction
import mk.vnuche.reminders.DoseReportWorker
import mk.vnuche.reminders.DoseSync
import mk.vnuche.reminders.ReminderScheduler
import mk.vnuche.therapy.DoctorUpdateNotifications
import mk.vnuche.util.Translit
import mk.vnuche.data.VoiceResponse
import mk.vnuche.voice.Earcon
import mk.vnuche.voice.FastPath
import mk.vnuche.voice.VoiceRecorder
import mk.vnuche.vitals.VitalsAlerts
import java.time.LocalDateTime

/** What the voice assistant is doing now; drives the mic button and the "thinking" bubble. */
enum class Phase { IDLE, LISTENING, THINKING, SPEAKING }

/** Screens of the redesign (design/baba-vero-dizajn): 1/1b HOME, 2 MEDS, 3 RECORDING, 4 CHAT. */
enum class Screen { HOME, MEDS, RECORDING, CHAT }

/** A button inside an assistant message. Never run without the senior's tap (except HELP). */
sealed interface ChatAction {
    val label: String
    data class Call(val contact: Contact) : ChatAction { override val label = "Повикај сега" }
}

/** One bubble of the chat (screen 4). [id] is the LazyColumn key. */
data class ChatMessage(
    val id: Long,
    val fromUser: Boolean,
    val text: String,
    /** Length of the spoken message, for "Вие · гласовна 0:04". */
    val voiceSeconds: Int? = null,
    val action: ChatAction? = null,
    /** An answer from health data; not sent back as context while the phone is locked. */
    val health: Boolean = false,
)

/** The call (3 s) or SOS (5 s) countdown shown by [CountdownOverlay]; [label] is who gets called. */
data class Countdown(val label: String, val secondsLeft: Int, val isSos: Boolean)

/** Everything the screens draw. One immutable snapshot, updated only through [HomeViewModel]. */
data class HomeUi(
    val paired: Boolean,
    val phase: Phase = Phase.IDLE,
    val addressAs: String? = null,
    val contacts: List<Contact> = emptyList(),
    /** Most called people from the phone's own call log, not already in [contacts]. */
    val frequent: List<Contact> = emptyList(),
    /** The last line spoken aloud, for "повтори". */
    val said: String = "",
    val countdown: Countdown? = null,
    val pairingError: String? = null,
    val screen: Screen = Screen.HOME,
    /** Current conversation, oldest first. Cleared by "Заврши". */
    val messages: List<ChatMessage> = emptyList(),
    /** Today's doses only, earliest first. */
    val doses: List<DoseSlot> = emptyList(),
    /** Next dose still to come today ("Следен во 20:00"). */
    val nextDose: DoseSlot? = null,
    /** Earliest dose today whose time passed without "Го зедов": shown in red. */
    val lateDose: DoseSlot? = null,
    /** Non-null inside the reminder window: the home "Мои лекови" button turns amber (screen 1b). */
    val dueDose: DoseSlot? = null,
    /** When recording started (SystemClock.elapsedRealtime), for the timer on screen 3. */
    val recordingSince: Long? = null,
    /** Live microphone level 0..1 for the waves on screen 3. */
    val micLevel: Float = 0f,
)

/** A question the phone asked and is waiting on a yes/no answer for. */
private sealed interface Pending {
    /**
     * Asking "Мислите на [options].first()?". [sms] set: the message, already read back in the same
     * question, is sent on a spoken "да" without asking for it again (SMS is voice only, no button).
     */
    data class ChooseContact(val options: List<Contact>, val sms: String? = null) : Pending
}

/**
 * State and logic of the whole launcher UI: pairing, config, dose reminders, the voice turn
 * (record, `/voice`, act), the yes/no follow-ups, call and SOS countdowns. All state changes run on
 * the main thread; blocking work (recording, address book, network) is moved to Dispatchers.IO.
 */
class HomeViewModel(app: Application) : AndroidViewModel(app) {
    private val ctx: Context get() = getApplication()
    private val c = ctx.container
    private val recorder = VoiceRecorder()

    private val _ui = MutableStateFlow(HomeUi(paired = c.prefs.isPaired))
    val ui: StateFlow<HomeUi> = _ui.asStateFlow()

    private var turnJob: Job? = null
    private var countdownJob: Job? = null
    private var pending: Pending? = null

    /** Whole address book, most called first (PhoneContacts); stays on the phone. */
    private var phoneBook: List<Contact> = emptyList()
    private var prefetchJob: Job? = null
    private var configJob: Job? = null
    private var medications: List<Medication> = emptyList()
    private var alertPhrases: List<String> = emptyList()
    private var nextMessageId = 0L
    /** Vitals alerts waiting until the phone is free (not listening, thinking, speaking or counting down);
     *  the 5 s poll loop retries them. */
    private val alertQueue = ArrayDeque<VitalsAlert>()

    init {
        if (c.prefs.isPaired) loadConfig()
        viewModelScope.launch { c.doses.taken.collect { refreshDoses() } }
        viewModelScope.launch {
            while (true) {
                delay(30_000)
                // Doses confirmed on the senior's other phone or by voice; the store update refreshes the UI.
                if (c.prefs.isPaired) DoseSync.pullQuietly(ctx)
                refreshDoses()
            }
        }
        // Vitals alerts (live vitals demo): poll every 5 s while the app is on screen; the phone speaks them.
        viewModelScope.launch {
            while (true) {
                delay(ALERT_POLL_MS)
                if (VitalsAlerts.foreground && c.prefs.isPaired) {
                    alertQueue.addAll(VitalsAlerts.pollQuietly(ctx))
                    announceNextAlert()
                }
            }
        }
        // The chat closes itself after a quiet minute: nothing recorded, thought about or read aloud.
        viewModelScope.launch {
            ui.map { it.screen == Screen.CHAT && it.phase == Phase.IDLE && it.countdown == null }
                .distinctUntilChanged()
                .collectLatest { idle -> if (idle) { delay(CHAT_IDLE_MS); endChat() } }
        }
    }

    // ------------------------------------------------------------------ navigation

    fun openMeds() = _ui.update { it.copy(screen = Screen.MEDS) }

    /** MainActivity onStart/onStop: only the app on screen speaks alerts; otherwise the worker notifies. */
    fun setForeground(on: Boolean) {
        VitalsAlerts.foreground = on
    }

    fun goHome() = _ui.update { it.copy(screen = Screen.HOME) }

    /** "Заврши": the conversation ends and the home screen returns. */
    fun endChat() {
        turnJob?.cancel()
        recorder.stop()
        c.speaker.stop()
        pending = null
        _ui.update { it.copy(screen = Screen.HOME, messages = emptyList(), phase = Phase.IDLE, recordingSince = null, micLevel = 0f) }
    }

    /** "Готово" on screen 3: stop recording; the reply appears in the chat. */
    fun onRecordingDone() {
        recorder.stop()
        _ui.update { it.copy(screen = Screen.CHAT) }
    }

    fun onChatAction(action: ChatAction) {
        pending = null
        when (action) {
            is ChatAction.Call -> callWithCountdown(action.contact)
        }
    }

    // ------------------------------------------------------------------ medications

    fun markTaken(slot: DoseSlot) {
        val already = slot.key in c.doses.taken.value
        c.doses.markTaken(slot.key)
        if (!already) DoseReportWorker.enqueue(ctx, slot) // the caregiver page shows which medicine was taken
        ReminderScheduler.onTakenInApp(ctx, slot.key) // clears the notification and its 15-min repeat
    }

    private fun refreshDoses() {
        val now = LocalDateTime.now()
        val slots = Doses.today(medications, now.toLocalDate(), c.doses.taken.value)
        _ui.update { it.copy(doses = slots, nextDose = Doses.next(slots, now), dueDose = Doses.reminderDue(slots, now), lateDose = Doses.late(slots, now)) }
    }

    /** Also runs after the permission dialog closes, so contacts appear once access is granted. */
    fun onResume() {
        c.doses.refresh() // "Го зедов" may have been pressed in a notification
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

    /** Loads config, then the address book. Skipped while a load runs (init and onResume both call it). */
    private fun loadConfig() {
        if (configJob?.isActive == true) return
        configJob = viewModelScope.launch { loadConfigNow() }
    }

    private suspend fun loadConfigNow() {
        runCatching { c.api.deviceConfig() }.onSuccess { cfg ->
            (cfg.senior.settings["tts_rate"] as? JsonPrimitive)?.floatOrNull?.let { c.speaker.rate = it }
            medications = cfg.medications
            alertPhrases = cfg.alertPhrases
            ReminderScheduler.reschedule(ctx, cfg.medications)
            DoctorUpdateNotifications.notifyNew(ctx, cfg.doctorUpdates)
            DoseSync.pullQuietly(ctx)
            refreshDoses()
            _ui.update {
                it.copy(addressAs = cfg.senior.addressAs, contacts = cfg.contacts)
            }
        }
        // TODO(B6): cache config in Room so photo tiles work offline after a restart.
        loadPhoneBook()
        prefetchVoice()
    }

    private suspend fun loadPhoneBook() {
        val ranked = withContext(Dispatchers.IO) { PhoneContacts.load(ctx) }
        phoneBook = ranked.map { it.contact }
        val family = _ui.value.contacts.map { PhoneContacts.key(it.phone) }.toSet()
        val frequent = ranked.filter { it.score > 0 && PhoneContacts.key(it.contact.phone) !in family }
            .take(MAX_FREQUENT).map { it.contact }
        _ui.update { it.copy(frequent = frequent) }
    }

    /** Caches the lines that must play instantly or offline (one voice only: OmniVoice). */
    private fun prefetchVoice() {
        if (prefetchJob?.isActive == true) return
        val ui = _ui.value
        val phrases = FIXED_PHRASES + alertPhrases + (ui.contacts + ui.frequent).map { callLine(it) }
        prefetchJob = viewModelScope.launch { c.speaker.prefetch(phrases) }
    }

    // ------------------------------------------------------------------ mic button

    fun onMicTap() {
        if (_ui.value.countdown != null) { cancelCountdown(); return }
        when (_ui.value.phase) {
            Phase.SPEAKING -> { // interrupt the reply and listen right away
                c.speaker.stop()
                turnJob?.cancel()
                startTurn()
            }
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
            c.speaker.stop()
            // From home the recording screen opens; inside the chat the mic records in place.
            _ui.update {
                val next = if (it.screen == Screen.CHAT) Screen.CHAT else Screen.RECORDING
                it.copy(screen = next, phase = Phase.LISTENING, recordingSince = SystemClock.elapsedRealtime(), micLevel = 0f)
            }
            Earcon.start()
            val wav = withContext(Dispatchers.IO) { recorder.record { level -> _ui.update { it.copy(micLevel = level) } } }
            Earcon.stop()
            _ui.update { it.copy(screen = Screen.CHAT, recordingSince = null, micLevel = 0f) }
            if (wav == null) {
                say("Не Ве слушнав. Притиснете го копчето и зборувајте.")
                return@launch
            }
            setPhase(Phase.THINKING)
            val resp = try {
                // Latin names go in Cyrillic: the senior speaks Macedonian and the model answers in Cyrillic.
                c.api.voice(
                    wav, null, deviceUnlocked(), _ui.value.frequent.map { Translit.toCyrillic(it.displayName) },
                    history = chatHistory(),
                )
            } catch (e: CancellationException) {
                throw e // "Заврши" or a new tap: no "no internet" line after the turn was cancelled
            } catch (_: Exception) {
                say("Немам врска со интернет. Притиснете ја сликата за да се јавите.")
                return@launch
            }
            if (resp.transcript.isNotBlank()) {
                addMessage(ChatMessage(nextMessageId++, fromUser = true, text = resp.transcript, voiceSeconds = wavSeconds(wav)))
            }
            // "Го зедов лекот" is recorded on the server: mark it here at once, not at the next poll.
            viewModelScope.launch { DoseSync.pullQuietly(ctx) }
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
        if (action != null) execute(action) else say(resp.say, health = resp.health)
    }

    /**
     * The current chat as context for the next turn (the backend remembers nothing between turns).
     * Phone numbers are masked: numbers never leave the phone.
     */
    private fun chatHistory(): List<HistoryItem> =
        _ui.value.messages.takeLast(MAX_HISTORY).map { m ->
            HistoryItem(
                role = if (m.fromUser) "user" else "assistant",
                text = m.text.replace(PHONE_NUMBER, "[број]"),
                health = m.health,
            )
        }

    // ------------------------------------------------------------------ vitals alerts (live vitals demo)

    /**
     * Speaks the oldest queued alert once the phone is free: the chat opens with the alert text and a
     * "Повикај сега" button for the first emergency contact, the phone asks "Сакате да ѝ се јавам?" and
     * listens; "да" calls (with the usual 3 s countdown), "не" ends it. No 194 offer.
     */
    private fun announceNextAlert() {
        val busy = turnJob?.isActive == true || countdownJob?.isActive == true || _ui.value.phase != Phase.IDLE
        if (busy || alertQueue.isEmpty()) return
        val alert = alertQueue.removeFirst()
        turnJob = viewModelScope.launch {
            val caregiver = _ui.value.contacts.filter { it.isEmergency }.minByOrNull { it.emergencyOrder ?: 99 }
            pending = caregiver?.let { Pending.ChooseContact(listOf(it)) }
            _ui.update { it.copy(screen = Screen.CHAT) }
            val text = alert.text.ifBlank { alert.say.joinToString(" ") }
            say(text, caregiver?.let { ChatAction.Call(it) }, parts = alert.say, health = true)
            if (caregiver != null) listenAfterThisTurn()
        }
    }

    // ------------------------------------------------------------------ actions (B12)

    private suspend fun execute(action: VoiceAction) {
        when (action.type) {
            "emergency" -> startSos(critical = action.arg("severity") == "critical")
            "call_contact" -> {
                val spoken = action.arg("nickname").orEmpty()
                val matches = findContacts(spoken)
                when (matches.size) {
                    0 -> say("Не најдов контакт „$spoken“.")
                    1 -> offerCall(matches.first())
                    else -> askAbout(matches)
                }
            }
            "call_back" -> {
                val which = action.arg("which") ?: "last"
                val last = withContext(Dispatchers.IO) { PhoneContacts.lastCall(ctx, which) }
                if (last == null) {
                    say(if (which == "missed") "Немате пропуштени повици." else "Не најдов скорешен повик.")
                } else {
                    offerCall(named(last))
                }
            }
            "send_sms" -> {
                val spoken = action.arg("nickname").orEmpty()
                val text = action.arg("message").orEmpty().trim()
                val matches = findContacts(spoken)
                when {
                    text.isEmpty() -> say("Кажете ми на кого и што да напишам во пораката.")
                    matches.isEmpty() -> say("Не најдов контакт „$spoken“.")
                    else -> askAbout(matches, sms = text) // one question: who, and the message read back
                }
            }
            // TODO(B15) read_messages, TODO(B18) set_reminder
            else -> say("Тоа уште не го знам да го направам.")
        }
    }

    /** Family tiles first; then anyone in the phone's address book (Cyrillic or Latin), most called first. */
    private fun findContacts(spoken: String): List<Contact> =
        PhoneActions.resolve(spoken, _ui.value.contacts)
            .ifEmpty { PhoneActions.resolve(spoken, phoneBook).take(MAX_CHOICES) }

    /** A call-log entry with the best name we have: family tile, address book, else the digits. */
    private fun named(entry: Contact): Contact {
        val k = PhoneContacts.key(entry.phone)
        val known = (_ui.value.contacts + phoneBook).firstOrNull { PhoneContacts.key(it.phone) == k }
        return when {
            known != null -> known
            entry.nickname.isNotBlank() -> entry
            else -> entry.copy(nickname = "бројот ${entry.phone.chunked(3).joinToString(" ")}")
        }
    }

    private suspend fun sendSms(contact: Contact, text: String) {
        if (!hasPermission(Manifest.permission.SEND_SMS)) {
            say("Дозволете испраќање пораки во поставките.")
            return
        }
        val ok = withContext(Dispatchers.IO) { PhoneActions.sendSms(ctx, contact.phone, text) }
        if (ok) sayWithName(contact.displayName) { "Пораката до $it е испратена." }
        else say("Пораката не се испрати. Обидете се пак.")
    }

    /** Calls only after a tap on "Повикај сега" or a spoken "да". */
    private suspend fun offerCall(contact: Contact) {
        pending = Pending.ChooseContact(listOf(contact))
        sayWithName(contact.displayName, ChatAction.Call(contact)) { "Да се јавам на $it?" }
    }

    /** "Мислите на Tato? Ќе напишам: „…“" — for a message the answer "да" sends it right away. */
    private suspend fun askAbout(options: List<Contact>, sms: String? = null) {
        pending = Pending.ChooseContact(options, sms)
        val first = options.first()
        // SMS is voice only: no button, the answer is a spoken "да" or "не".
        sayWithName(first.displayName, if (sms == null) ChatAction.Call(first) else null) { name ->
            if (sms == null) "Мислите на $name?" else "Мислите на $name? Ќе напишам: „$sms“"
        }
        listenAfterThisTurn()
    }

    /**
     * Says a line with a contact's name: the chat shows the name as saved ("Tato", Latin or Cyrillic),
     * so the senior sees exactly which contact; the voice says it in Cyrillic ("Тато") so it sounds Macedonian.
     */
    private suspend fun sayWithName(name: String, action: ChatAction? = null, line: (String) -> String) =
        say(line(name), action, spoken = line(Translit.toCyrillic(name)))

    /** Listens for the yes/no answer as soon as the current turn finishes. */
    private suspend fun listenAfterThisTurn() {
        val current = currentCoroutineContext()[Job]
        viewModelScope.launch {
            current?.join()
            if (current?.isCancelled != true) startTurn() // not after "Заврши" or an interrupting tap
        }
    }

    private suspend fun answerPending(p: Pending, yes: Boolean) {
        when (p) {
            is Pending.ChooseContact -> when {
                yes && p.sms != null -> sendSms(p.options.first(), p.sms)
                yes -> callWithCountdown(p.options.first())
                p.options.size > 1 -> askAbout(p.options.drop(1), p.sms)
                p.sms != null -> say("Добро, не ја испратив.")
                else -> say("Добро, откажано.")
            }
        }
    }

    /** Photo tiles call directly: works offline, no voice needed. */
    fun onContactTap(contact: Contact) = callWithCountdown(contact)

    private fun callWithCountdown(contact: Contact) {
        countdownJob?.cancel()
        countdownJob = viewModelScope.launch {
            val line = launch { c.speaker.speak(callLine(contact), maxWaitMs = COUNTDOWN_VOICE_WAIT_MS) }
            for (s in 3 downTo 1) {
                _ui.update { it.copy(countdown = Countdown(contact.displayName, s, isSos = false)) }
                delay(1000)
            }
            _ui.update { it.copy(countdown = null) }
            line.cancel() // a late line must not talk over the call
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
            val who = if (critical) SOS_AMBULANCE else SOS_FAMILY
            val line = launch { c.speaker.speak(sosLine(who), maxWaitMs = COUNTDOWN_VOICE_WAIT_MS) }
            for (s in 5 downTo 1) {
                _ui.update { it.copy(countdown = Countdown(who, s, isSos = true)) }
                delay(1000)
            }
            _ui.update { it.copy(countdown = null) }
            line.cancel()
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

    /**
     * Shows [text] in the chat and speaks [spoken] (the same text, except Latin names in Cyrillic).
     * [parts]: speak these sentences one after another instead (cached fixed sentences play at once).
     */
    private suspend fun say(
        text: String,
        action: ChatAction? = null,
        spoken: String = text,
        health: Boolean = false,
        parts: List<String> = emptyList(),
    ) {
        if (_ui.value.screen == Screen.CHAT || _ui.value.screen == Screen.RECORDING) {
            addMessage(ChatMessage(nextMessageId++, fromUser = false, text = text, action = action, health = health))
        }
        _ui.update { it.copy(said = spoken, phase = Phase.SPEAKING) }
        if (parts.isEmpty()) c.speaker.speak(spoken) else parts.forEach { c.speaker.speak(it) }
        setPhase(Phase.IDLE)
    }

    private fun addMessage(m: ChatMessage) = _ui.update { it.copy(messages = it.messages + m) }

    /** 16 kHz mono PCM16 WAV with a 44-byte header. */
    private fun wavSeconds(wav: ByteArray) = ((wav.size - 44) / 32_000).coerceAtLeast(1)

    private fun setPhase(p: Phase) = _ui.update { it.copy(phase = p) }

    private fun hasPermission(p: String) =
        ContextCompat.checkSelfPermission(ctx, p) == PackageManager.PERMISSION_GRANTED

    /** Health answers are refused by the backend while locked (B20). */
    private fun deviceUnlocked(): Boolean =
        !(ctx.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager).isDeviceLocked

    companion object {
        private const val CHAT_IDLE_MS = 60_000L
        /** Vitals alerts are polled this often while the app is on screen. */
        private const val ALERT_POLL_MS = 5_000L
        private const val MAX_FREQUENT = 4
        private const val MAX_CHOICES = 3
        /** Chat messages sent as context; the backend keeps the last 12 too. */
        private const val MAX_HISTORY = 12
        /** 6+ digits, with spaces, dashes or a leading +: masked before the chat leaves the phone. */
        private val PHONE_NUMBER = Regex("\\+?\\d[\\d\\s-]{4,}\\d")
        /** Countdown lines are prefetched; an uncached one may wait this long, then the countdown runs silent. */
        private const val COUNTDOWN_VOICE_WAIT_MS = 1500L

        /** Who the SOS countdown names: the emergency number (critical) or the emergency contacts. */
        private const val SOS_AMBULANCE = "Брзата помош"
        private const val SOS_FAMILY = "Вашите блиски"

        private fun callLine(contact: Contact) = "Се јавувам на ${Translit.toCyrillic(contact.displayName)}."
        private fun sosLine(who: String) = "За 5 секунди ги викам $who. Притиснете откажи ако не треба."

        /** Spoken without the network: cached ahead of time. */
        private val FIXED_PHRASES = listOf(
            sosLine(SOS_FAMILY), sosLine(SOS_AMBULANCE),
            "Откажано.", "Добро.", "Добро, откажано.", "Добро, ќе зборувам побавно.",
            "Не Ве слушнав. Притиснете го копчето и зборувајте.",
            "Немам врска со интернет. Притиснете ја сликата за да се јавите.",
            "Дозволете го микрофонот во поставките.",
            "Тоа уште не го знам да го направам.",
            "Добро, не ја испратив.",
        )
    }
}
