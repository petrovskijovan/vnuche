package mk.vnuche.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Records one utterance: 16 kHz mono PCM16, returned as WAV bytes in memory (never written to disk).
 *
 * Ends when: [stop] is called (second tap), ~2 s of silence after speech, or 15 s total.
 * Returns null if no speech was heard within 8 s.
 *
 * VAD is a simple energy threshold over an adaptive noise floor.
 * TODO(B8): replace with Silero VAD and move capture into a microphone foreground service.
 */
class VoiceRecorder {
    private val stopRequested = AtomicBoolean(false)

    fun stop() = stopRequested.set(true)

    /**
     * Blocking; call from Dispatchers.IO. Caller must hold RECORD_AUDIO.
     * [onLevel] gets the loudness 0..1 every 20 ms frame (drives the waves on screen 3).
     */
    @SuppressLint("MissingPermission")
    fun record(onLevel: (Float) -> Unit = {}): ByteArray? {
        stopRequested.set(false)
        val minBuf = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        // Throws if the permission was revoked or the mic is unavailable: treat as "heard nothing".
        val rec = runCatching {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, max(minBuf, FRAME * 2 * 4),
            )
        }.getOrNull() ?: return null
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            return null
        }
        val pcm = ByteArrayOutputStream()
        val frame = ShortArray(FRAME)
        var frames = 0
        var noiseFloor = 0.0
        var speechFrames = 0
        var speechStarted = false
        var silentFrames = 0
        try {
            // A recorder that cannot start must not crash the launcher; the caller says "Не Ве слушнав".
            try { rec.startRecording() } catch (_: IllegalStateException) { return null }
            while (!stopRequested.get()) {
                val n = rec.read(frame, 0, FRAME)
                if (n <= 0) break
                frames++
                writePcm(pcm, frame, n)
                val level = rms(frame, n)
                onLevel((level / LEVEL_FULL_SCALE).toFloat().coerceIn(0f, 1f))

                if (frames <= CALIBRATION_FRAMES) {
                    noiseFloor += level / CALIBRATION_FRAMES
                    continue
                }
                val threshold = max(MIN_THRESHOLD, noiseFloor * 3)
                if (level > threshold) {
                    speechFrames++
                    silentFrames = 0
                    if (speechFrames >= 3) speechStarted = true
                } else {
                    speechFrames = 0
                    if (speechStarted) silentFrames++
                }

                if (speechStarted && silentFrames >= SILENCE_END_FRAMES) break
                if (!speechStarted && frames >= NO_SPEECH_FRAMES) return null
                if (frames >= MAX_FRAMES) break
            }
        } finally {
            try { rec.stop() } catch (_: IllegalStateException) { }
            rec.release()
        }
        // A manual stop before any detected speech still sends the audio: the senior may speak softly.
        if (!speechStarted && frames < CALIBRATION_FRAMES * 2) return null
        return wav(pcm.toByteArray())
    }

    private fun rms(buf: ShortArray, n: Int): Double {
        var sum = 0.0
        for (i in 0 until n) sum += buf[i].toDouble() * buf[i]
        return sqrt(sum / n)
    }

    private fun writePcm(out: ByteArrayOutputStream, buf: ShortArray, n: Int) {
        val bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
        for (i in 0 until n) bb.putShort(buf[i])
        out.write(bb.array(), 0, n * 2)
    }

    private fun wav(pcm: ByteArray): ByteArray {
        val h = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        h.put("RIFF".toByteArray()); h.putInt(36 + pcm.size); h.put("WAVE".toByteArray())
        h.put("fmt ".toByteArray()); h.putInt(16); h.putShort(1); h.putShort(1)
        h.putInt(RATE); h.putInt(RATE * 2); h.putShort(2); h.putShort(16)
        h.put("data".toByteArray()); h.putInt(pcm.size)
        return h.array() + pcm
    }

    private companion object {
        const val LEVEL_FULL_SCALE = 6_000.0   // RMS treated as a full wave
        const val RATE = 16_000
        const val FRAME = 320                  // 20 ms
        const val CALIBRATION_FRAMES = 10      // first 200 ms estimate the room noise
        const val MIN_THRESHOLD = 400.0
        const val SILENCE_END_FRAMES = 100     // 2 s
        const val NO_SPEECH_FRAMES = 400       // 8 s
        const val MAX_FRAMES = 750             // 15 s
    }
}
