package mk.vnuche.reminders

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import mk.vnuche.container
import mk.vnuche.data.DoseSlot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.time.LocalDateTime

private const val SYNC_TIMEOUT_MS = 4_000L

/** Handles the dose alarm, the repeat/snooze follow-ups and the two notification actions. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val at = intent.getStringExtra(ReminderScheduler.EXTRA_AT)
            ?.let { runCatching { LocalDateTime.parse(it) }.getOrNull() }
        val medName = intent.getStringExtra(ReminderScheduler.EXTRA_MED)
        when (intent.action) {
            ReminderScheduler.ACTION_DUE -> {
                // A dose already confirmed on the senior's other phone (or by voice) must not ring
                // here: pull first, briefly; offline or slow, remind with what the phone knows.
                val result = goAsync()
                CoroutineScope(Dispatchers.IO).launch {
                    try {
                        withTimeoutOrNull(SYNC_TIMEOUT_MS) { DoseSync.pullQuietly(context) }
                        onDue(context, at)
                    } finally {
                        result.finish()
                    }
                }
            }
            ReminderScheduler.ACTION_FOLLOW_UP -> if (at != null && medName != null) {
                onFollowUp(context, at, medName, intent.getBooleanExtra(ReminderScheduler.EXTRA_REPEAT, false))
            }
            ReminderScheduler.ACTION_TAKEN -> if (at != null && medName != null) {
                val key = DoseSlot.keyOf(at.toLocalDate(), at.toLocalTime(), medName)
                // Null when already taken: then it was already reported to the caregiver.
                val slot = ReminderScheduler.slotsAt(context, at, medName).firstOrNull()
                // Same store as screen 2 and the home reminder: marks the dose taken everywhere.
                context.container.doses.markTaken(key)
                if (slot != null) DoseReportWorker.enqueue(context, slot)
                ReminderScheduler.onTakenInApp(context, key)
            }
            ReminderScheduler.ACTION_SNOOZE -> if (at != null && medName != null) {
                val slot = ReminderScheduler.slotsAt(context, at, medName).firstOrNull()
                val key = DoseSlot.keyOf(at.toLocalDate(), at.toLocalTime(), medName)
                ReminderNotifications.cancel(context, key)
                if (slot != null) ReminderScheduler.scheduleFollowUp(context, slot, ReminderScheduler.SNOOZE_MINUTES, repeat = false)
            }
        }
    }

    /** Dose time: one notification per untaken medicine at this time, then arm the next alarm. */
    private fun onDue(context: Context, at: LocalDateTime?) {
        if (at != null) {
            for (slot in ReminderScheduler.slotsAt(context, at)) {
                ReminderNotifications.show(context, slot)
                ReminderScheduler.scheduleFollowUp(context, slot, ReminderScheduler.REPEAT_MINUTES, repeat = true)
            }
        }
        val after = ReminderScheduler.searchStart(at, LocalDateTime.now())
        ReminderScheduler.scheduleNext(context, ReminderScheduler.loadMeds(context), after)
    }

    private fun onFollowUp(context: Context, at: LocalDateTime, medName: String, isRepeat: Boolean) {
        context.container.doses.refresh() // the 5-min sync may have marked it taken meanwhile
        // Skipped when taken meanwhile or when the doctor removed the medicine/time.
        val slot = ReminderScheduler.slotsAt(context, at, medName).firstOrNull() ?: return
        ReminderNotifications.show(context, slot)
        if (isRepeat) {
            // TODO(caregiver alert): 30 min after the dose time without "Го зедов", notify the
            // caregiver. There is no backend endpoint for this yet; when there is, schedule one more
            // follow-up here (+15 min) that calls it instead of re-posting the notification.
        } else {
            // After a snooze the reminder repeats once more with sound if still unconfirmed.
            ReminderScheduler.scheduleFollowUp(context, slot, ReminderScheduler.REPEAT_MINUTES, repeat = true)
        }
    }
}

/**
 * Restores the next-dose alarm after a restart, an app update, a clock/time-zone change or when
 * exact alarms are allowed in settings (switches the alarm from inexact to exact).
 */
class BootReceiver : BroadcastReceiver() {
    private companion object {
        // AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED (API 31; minSdk is 29).
        const val EXACT_ALARM_ALLOWED = "android.app.action.SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED"
    }

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            Intent.ACTION_TIME_CHANGED,
            Intent.ACTION_TIMEZONE_CHANGED,
            EXACT_ALARM_ALLOWED,
            -> ReminderScheduler.reschedule(context, ReminderScheduler.loadMeds(context))
        }
    }
}
