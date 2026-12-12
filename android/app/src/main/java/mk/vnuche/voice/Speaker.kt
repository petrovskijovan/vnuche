package mk.vnuche.voice

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.util.Locale
import java.util.UUID
import kotlin.coroutines.resume

/**
 * Two voices:
 * - Server voice: OmniVoice (Macedonian) from the VEZILKA gateway via the backend `/tts`.
 *   Used for assistant answers. Many phones have no Macedonian TTS, so this is the main voice.
 * - On-device TextToSpeech (RHVoice "Kiko" when installed): instant and offline. Used for
 *   call and SOS countdown lines, and as the fallback whenever the server voice fails.
 */
class Speaker(
    context: Context,
    private val serverVoice: (suspend (String) -> ByteArray)? = null,
) {
    @Volatile var ready = false
        private set
    @Volatile var hasMacedonian = false
        private set

    /** Default ~85% speed for seniors; "зборувај побавно" lowers it. */
    var rate: Float = 0.85f

    private val cacheDir = context.applicationContext.cacheDir
    private var pending: Pair<String, CancellableContinuation<Unit>>? = null

    /** Ends the WAV that is playing now (tap-to-interrupt); null when nothing plays. */
    @Volatile private var stopPlayback: (() -> Unit)? = null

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

    /**
     * Speaks [text] and suspends until it finishes or is stopped. Cancelling the coroutine stops speech.
     * [useServerVoice] tries the Macedonian server voice first and falls back to on-device TTS.
     */
    suspend fun speak(text: String, useServerVoice: Boolean = false) {
        if (text.isBlank()) return
        val voice = serverVoice
        if (useServerVoice && voice != null) {
            val wav = withTimeoutOrNull(SERVER_TIMEOUT_MS) {
                runCatching { voice(text) }
                    .onFailure { Log.w(TAG, "server voice failed, using on-device TTS", it) }
                    .getOrNull()
            }
            if (wav != null) {
                when (playWav(wav)) {
                    Played.DONE, Played.STOPPED -> return
                    Played.FAILED -> Unit // fall through to the on-device voice
                }
            }
        }
        speakOnDevice(text)
    }

    private suspend fun speakOnDevice(text: String) {
        if (!ready) return
        suspendCancellableCoroutine { cont ->
            val id = UUID.randomUUID().toString()
            synchronized(this) { pending = id to cont }
            tts.setSpeechRate(rate)
            tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, id)
            cont.invokeOnCancellation { tts.stop() }
        }
    }

    private enum class Played { DONE, STOPPED, FAILED }

    /** Plays a WAV and suspends until it ends or [stop] is called. */
    private suspend fun playWav(wav: ByteArray): Played {
        val file = withContext(Dispatchers.IO) {
            File.createTempFile("say", ".wav", cacheDir).apply { writeBytes(wav) }
        }
        return try {
            suspendCancellableCoroutine { cont ->
                val mp = MediaPlayer()
                var released = false
                fun end(result: Played) {
                    if (released) return
                    released = true
                    stopPlayback = null
                    runCatching { mp.stop() }
                    mp.release()
                    if (cont.isActive) cont.resume(result)
                }
                stopPlayback = { end(Played.STOPPED) }
                cont.invokeOnCancellation { end(Played.STOPPED) }
                try {
                    mp.setAudioAttributes(
                        AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_ASSISTANT)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build()
                    )
                    mp.setDataSource(file.absolutePath)
                    mp.setOnCompletionListener { end(Played.DONE) }
                    mp.setOnErrorListener { _, _, _ -> end(Played.FAILED); true }
                    mp.prepare()
                    // OmniVoice speaks at a natural pace; slow it in step with the senior's setting.
                    mp.playbackParams = mp.playbackParams.setSpeed((rate / DEFAULT_RATE).coerceIn(0.6f, 1.2f))
                    mp.start()
                } catch (e: Exception) {
                    Log.w(TAG, "could not play server voice", e)
                    end(Played.FAILED)
                }
            }
        } finally {
            withContext(Dispatchers.IO) { file.delete() }
        }
    }

    /** Tap-to-interrupt. */
    fun stop() {
        stopPlayback?.invoke()
        tts.stop()
        val p = synchronized(this) { pending.also { pending = null } }
        p?.second?.let { if (it.isActive) it.resume(Unit) }
    }

    private companion object {
        const val TAG = "Speaker"
        const val DEFAULT_RATE = 0.85f
        const val SERVER_TIMEOUT_MS = 10_000L
    }
}
