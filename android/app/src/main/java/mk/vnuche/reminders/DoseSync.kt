package mk.vnuche.reminders

import android.content.Context
import android.util.Log
import mk.vnuche.container
import mk.vnuche.data.DoseSlot
import java.time.LocalDateTime

/**
 * Keeps the senior's phones in step: pulls the doses taken anywhere (another phone's "Го зедов", a
 * voice "го зедов лекот") from `GET /device/doses`, marks them taken here, and clears their
 * notifications and repeats. Taken never turns back to untaken, so merging is a plain union.
 */
object DoseSync {
    private const val TAG = "DoseSync"

    /** Returns how many doses were new on this phone. Network errors propagate (IOException). */
    suspend fun pull(context: Context): Int {
        val c = context.container
        if (!c.prefs.isPaired) return 0
        val keys = c.api.takenDoses().mapNotNull { d ->
            runCatching { LocalDateTime.parse(d.scheduled) }.getOrNull()
                ?.let { at -> DoseSlot.keyOf(at.toLocalDate(), at.toLocalTime(), d.medication) }
        }
        val added = c.doses.merge(keys)
        if (added.isNotEmpty()) {
            added.forEach { ReminderScheduler.onTakenInApp(context, it) }
            // The next-dose alarm may point at a dose that is now taken.
            ReminderScheduler.reschedule(context, ReminderScheduler.loadMeds(context))
        }
        return added.size
    }

    /** [pull] that never throws: offline, the phone keeps what it knows. */
    suspend fun pullQuietly(context: Context): Int = try {
        pull(context)
    } catch (e: java.io.IOException) {
        Log.w(TAG, "dose sync offline: ${e.message}")
        0
    } catch (e: kotlinx.serialization.SerializationException) {
        Log.w(TAG, "dose sync: bad answer", e)
        0
    }
}
