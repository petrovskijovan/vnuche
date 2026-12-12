package mk.vnuche.voice

import android.content.Context
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.suspendCancellableCoroutine
import java.util.Locale
import java.util.UUID
import kotlin.coroutines.resume

/**
 * On-device Macedonian TTS (RHVoice "Kiko" when installed).
 * Used for everything in this skeleton; the server voice (task C8) plugs in later,
 * but reminders and SOS always stay on this offline voice.
 */
class Speaker(context: Context) {
    @Volatile var ready = false
        private set
    @Volatile var hasMacedonian = false
        private set

    /** Default ~85% speed for seniors; "зборувај побавно" lowers it. */
    var rate: Float = 0.85f

    private var pending: Pair<String, CancellableContinuation<Unit>>? = null

    private val tts: TextToSpeech

    init {
        tts = TextToSpeech(context.applicationContext) { status ->
            if (status == TextToSpeech.SUCCESS) {
                // TODO(B5): if hasMacedonian is false, setup offers to install RHVoice with the Kiko voice.
                val result = tts.setLanguage(Locale.forLanguageTag("mk-MK"))
                hasMacedonian = result >= TextToSpeech.LANG_AVAILABLE
                ready = true
            }
        }
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {}
            override fun onDone(utteranceId: String?) = finish(utteranceId)
            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) = finish(utteranceId)
            override fun onStop(utteranceId: String?, interrupted: Boolean) = finish(utteranceId)
        })
    }

    private fun finish(id: String?) {
        val p = synchronized(this) { pending?.takeIf { it.first == id }?.also { pending = null } }
        p?.second?.let { if (it.isActive) it.resume(Unit) }
    }

    /** Speaks [text] and suspends until it finishes or is stopped. Cancelling the coroutine stops speech. */
    suspend fun speak(text: String) {
        if (text.isBlank() || !ready) return
        suspendCancellableCoroutine { cont ->
            val id = UUID.randomUUID().toString()
            synchronized(this) { pending = id to cont }
            tts.setSpeechRate(rate)
            tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, id)
            cont.invokeOnCancellation { tts.stop() }
        }
    }

    /** Tap-to-interrupt. */
    fun stop() {
        tts.stop()
        val p = synchronized(this) { pending.also { pending = null } }
        p?.second?.let { if (it.isActive) it.resume(Unit) }
    }
}
