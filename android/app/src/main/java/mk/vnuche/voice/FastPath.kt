package mk.vnuche.voice

import android.media.AudioManager
import android.media.ToneGenerator

/**
 * Deterministic phrase matching on the transcript, used while the phone waits for a
 * yes/no answer or to cancel a countdown. No network or LLM involved.
 * TODO(B10): run on an on-device recognizer too, so these work offline.
 */
object FastPath {
    enum class Reply { YES, NO, STOP, REPEAT, SLOWER }

    // Explicit letter boundaries: \b is not reliably Unicode-aware for Cyrillic across regex engines.
    private fun words(alternatives: String, anchored: Boolean = false) =
        Regex((if (anchored) "^" else "(?<!\\p{L})") + "($alternatives)(?!\\p{L})")

    private val stop = words("стоп|откажи|прекини|не сакам")
    private val yes = words("да|аха|може|важи|секако|ајде", anchored = true)
    private val no = words("не|нее|немој", anchored = true)
    private val repeat = words("повтори|не те слушнав|што рече")
    private val slower = words("побавно|полека")

    fun match(transcript: String): Reply? {
        val t = transcript.lowercase().replace(Regex("[^\\p{L}\\p{N}\\s]"), " ").trim()
        return when {
            // Order matters: "не те слушнав" is REPEAT, not NO.
            stop.containsMatchIn(t) -> Reply.STOP
            repeat.containsMatchIn(t) -> Reply.REPEAT
            slower.containsMatchIn(t) -> Reply.SLOWER
            no.containsMatchIn(t) -> Reply.NO
            yes.containsMatchIn(t) -> Reply.YES
            else -> null
        }
    }
}

/**
 * Short tones so the senior knows when the phone starts and stops listening.
 * Best effort: ToneGenerator throws when the audio system has no free tone slot, and a missing beep
 * must never crash the launcher.
 */
object Earcon {
    private val tone by lazy { runCatching { ToneGenerator(AudioManager.STREAM_MUSIC, 80) }.getOrNull() }
    fun start() { tone?.startTone(ToneGenerator.TONE_PROP_BEEP, 150) }
    fun stop() { tone?.startTone(ToneGenerator.TONE_PROP_ACK, 150) }
}
