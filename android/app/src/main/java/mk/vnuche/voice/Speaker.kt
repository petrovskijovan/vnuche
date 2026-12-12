package mk.vnuche.voice

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.security.MessageDigest
import kotlin.coroutines.resume

/**
 * One voice only: OmniVoice (natural Macedonian speech) from the VEZILKA gateway via the backend
 * `/tts`. There is no robotic on-device fallback.
 *
 * Every phrase is cached on disk by its text, so repeated phrases play instantly and work offline.
 * [prefetch] fills the cache ahead of time for the lines that must never wait: call and SOS
 * countdowns, "Откажано.", the no-internet message. When a phrase is not cached and the server
 * cannot be reached, nothing is spoken; the screen still shows the text.
 */
class Speaker(
    context: Context,
    private val serverVoice: suspend (String) -> ByteArray,
) {
    /** Default ~85% speed for seniors; "зборувај побавно" lowers it. */
    var rate: Float = 0.85f

    /**
     * Versioned so a voice change on the server never mixes with old cached phrases: bump
     * [VOICE_VERSION] whenever the backend's OmniVoice voice (`TTS_VOICE`) changes.
     */
    private val dir = File(context.applicationContext.filesDir, "voice-$VOICE_VERSION").apply {
        mkdirs()
        parentFile?.listFiles { f -> f.isDirectory && (f.name == "voice" || f.name.startsWith("voice-")) && f != this }
            ?.forEach { it.deleteRecursively() }
    }
    private val fetchLock = Mutex() // the gateway serves one request per team at a time

    /** Ends the WAV that is playing now (tap-to-interrupt); null when nothing plays. */
    @Volatile private var stopPlayback: (() -> Unit)? = null

    /**
     * Speaks [text] and suspends until it finishes or is stopped. Cancelling the coroutine stops speech.
     * [maxWaitMs] bounds how long to wait for an uncached phrase (countdown lines must not lag).
     */
    suspend fun speak(text: String, maxWaitMs: Long = SERVER_TIMEOUT_MS) {
        if (text.isBlank()) return
        val file = withTimeoutOrNull(maxWaitMs) { audioFor(text) } ?: return
        play(file)
    }

    /** Synthesizes and caches phrases in the background; already cached ones cost nothing. */
    suspend fun prefetch(phrases: Collection<String>) {
        for (p in phrases.filter { it.isNotBlank() }.distinct()) audioFor(p)
    }

    private suspend fun audioFor(text: String): File? {
        val file = cacheFile(text)
        if (file.exists()) return file
        return fetchLock.withLock {
            if (file.exists()) return@withLock file
            val wav = runCatching { serverVoice(text) }
                .onFailure { Log.w(TAG, "OmniVoice unavailable", it) }
                .getOrNull() ?: return@withLock null
            withContext(Dispatchers.IO) {
                val tmp = File(dir, file.name + ".tmp")
                tmp.writeBytes(wav)
                tmp.renameTo(file)
                trimCache()
            }
            file.takeIf { it.exists() }
        }
    }

    private fun cacheFile(text: String): File {
        val h = MessageDigest.getInstance("SHA-256").digest(text.trim().toByteArray())
        return File(dir, h.joinToString("") { "%02x".format(it) }.take(32) + ".wav")
    }

    /** Keeps the newest [MAX_CACHED] phrases (each is ~100-300 KB). */
    private fun trimCache() {
        val files = dir.listFiles { f -> f.name.endsWith(".wav") } ?: return
        if (files.size <= MAX_CACHED) return
        files.sortedBy { it.lastModified() }.take(files.size - MAX_CACHED).forEach { it.delete() }
    }

    /** Plays a cached WAV and suspends until it ends or [stop] is called. */
    private suspend fun play(file: File) {
        file.setLastModified(System.currentTimeMillis()) // recently used phrases survive trimming
        suspendCancellableCoroutine { cont ->
            val mp = MediaPlayer()
            var released = false
            fun end() {
                if (released) return
                released = true
                stopPlayback = null
                try { mp.stop() } catch (_: IllegalStateException) { } // never prepared or already stopped
                mp.release()
                if (cont.isActive) cont.resume(Unit)
            }
            stopPlayback = { end() }
            cont.invokeOnCancellation { end() }
            try {
                mp.setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                mp.setDataSource(file.absolutePath)
                mp.setOnCompletionListener { end() }
                mp.setOnErrorListener { _, _, _ -> file.delete(); end(); true } // drop a broken cache entry
                mp.prepare()
                // OmniVoice speaks at a natural pace; slow it in step with the senior's setting.
                mp.playbackParams = mp.playbackParams.setSpeed((rate / DEFAULT_RATE).coerceIn(0.6f, 1.2f))
                mp.start()
            } catch (e: Exception) {
                Log.w(TAG, "could not play", e)
                file.delete()
                end()
            }
        }
    }

    /** Tap-to-interrupt. */
    fun stop() {
        stopPlayback?.invoke()
    }

    private companion object {
        const val TAG = "Speaker"
        const val DEFAULT_RATE = 0.85f
        const val SERVER_TIMEOUT_MS = 12_000L
        const val MAX_CACHED = 300
        const val VOICE_VERSION = 3 // 3: default OmniVoice voice again (2 was "male, low pitch")
    }
}
