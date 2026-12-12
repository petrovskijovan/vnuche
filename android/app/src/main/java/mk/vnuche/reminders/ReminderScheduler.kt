package mk.vnuche.reminders

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.core.content.edit
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json
import mk.vnuche.container
import mk.vnuche.data.DoseSlot
import mk.vnuche.data.Doses
import mk.vnuche.data.Medication
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Local pill reminders (design handoff, section 6). Works with the app closed: an exact alarm fires
 * at the next dose time, [ReminderReceiver] posts "Време е за лек", repeats it with sound after
 * 15 minutes if unconfirmed, and offers "Го зедов" / "Потсети ме за 10 мин".
 *
 * Only one "next dose" alarm exists at a time; each fire schedules the following one. The meds list
 * is kept in SharedPreferences so [BootReceiver] can reschedule after a restart. Doses and times are
 * never changed here: this only reminds of what the doctor entered.
 */
object ReminderScheduler {
    internal const val ACTION_DUE = "mk.vnuche.reminders.DUE"
    internal const val ACTION_FOLLOW_UP = "mk.vnuche.reminders.FOLLOW_UP"
    internal const val ACTION_TAKEN = "mk.vnuche.reminders.TAKEN"
    internal const val ACTION_SNOOZE = "mk.vnuche.reminders.SNOOZE"

    internal const val EXTRA_AT = "at"          // LocalDateTime of the dose, ISO
    internal const val EXTRA_MED = "med"        // Medication.name
    internal const val EXTRA_REPEAT = "repeat"  // follow-up is the 15-min repeat (not a snooze)

    internal const val REPEAT_MINUTES = 15L
    internal const val SNOOZE_MINUTES = 10L

    /** Follow-ups for doses older than this are dropped (e.g. a snooze chain left overnight). */
    private const val MAX_LATE_HOURS = 6L
    private const val LOOKAHEAD_DAYS = 8L
    /** A late due-alarm still catches doses that fell due this many minutes after it ([searchStart]). */
    private const val CATCH_UP_MINUTES = 60L

    private const val PREFS = "vnuche_reminders"
    private const val KEY_MEDS = "meds"
    private val json = Json { ignoreUnknownKeys = true }
    private val medsSerializer = ListSerializer(Medication.serializer())

    /**
     * Saves [meds] and (re)schedules the alarm for the next untaken dose. Call whenever the schedule
     * may have changed (after /device/config loads) and after boot. Idempotent.
     */
    fun reschedule(context: Context, meds: List<Medication>) {
        saveMeds(context, meds)
        scheduleNext(context, meds, after = LocalDateTime.now())
    }

    /** Cancels the notification and pending follow-ups of a dose confirmed inside the app (screen 2). */
    fun onTakenInApp(context: Context, key: String) {
        cancelFollowUp(context, key)
        ReminderNotifications.cancel(context, key)
    }

    // ------------------------------------------------------------------ internals

    internal fun loadMeds(context: Context): List<Medication> {
        val raw = prefs(context).getString(KEY_MEDS, null) ?: return emptyList()
        return runCatching { json.decodeFromString(medsSerializer, raw) }.getOrDefault(emptyList())
    }

    private fun saveMeds(context: Context, meds: List<Medication>) {
        prefs(context).edit { putString(KEY_MEDS, json.encodeToString(medsSerializer, meds)) }
    }

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** Schedules the next-dose alarm strictly after [after], or cancels it when nothing is left. */
    internal fun scheduleNext(context: Context, meds: List<Medication>, after: LocalDateTime) {
        val at = nextDoseTime(context, meds, after)
        if (at == null) alarms(context).cancel(duePendingIntent(context, null))
        else setAlarm(context, at, duePendingIntent(context, at))
    }

    private fun nextDoseTime(context: Context, meds: List<Medication>, after: LocalDateTime): LocalDateTime? {
        val doses = context.container.doses
        doses.refresh()
        val taken = doses.taken.value
        val today = after.toLocalDate()
        for (d in 0..LOOKAHEAD_DAYS) {
            val first = Doses.today(meds, today.plusDays(d), taken)
                .firstOrNull { !it.taken && it.date.atTime(it.time).isAfter(after) }
            if (first != null) return first.date.atTime(first.time)
        }
        return null
    }

    /**
     * Where to look for the next dose after the alarm for [at] fired at [now]. An inexact alarm can
     * arrive minutes late; searching from [at] (not [now]) keeps a dose that fell due in between, and
     * its alarm, set in the past, fires at once. Older than [CATCH_UP_MINUTES] (clock moved, missing
     * time) the search starts at [now] instead, so one late alarm never replays a whole day.
     */
    internal fun searchStart(at: LocalDateTime?, now: LocalDateTime): LocalDateTime =
        if (at != null && at.isAfter(now.minusMinutes(CATCH_UP_MINUTES))) at else now

    /** Untaken doses of the still-current schedule at exactly [at]. */
    internal fun slotsAt(context: Context, at: LocalDateTime, medName: String? = null): List<DoseSlot> {
        val doses = context.container.doses
        doses.refresh()
        return Doses.today(loadMeds(context), at.toLocalDate(), doses.taken.value)
            .filter { !it.taken && it.time == at.toLocalTime() && (medName == null || it.med.name == medName) }
    }

    /** Repeat (15 min, with sound) or snooze (10 min) for one dose. Replaces any earlier follow-up. */
    internal fun scheduleFollowUp(context: Context, slot: DoseSlot, minutes: Long, repeat: Boolean) {
        val at = slot.date.atTime(slot.time)
        val fireAt = LocalDateTime.now().plusMinutes(minutes)
        if (fireAt.isAfter(at.plusHours(MAX_LATE_HOURS))) return
        val intent = followUpIntent(context, slot.key)
            .putExtra(EXTRA_AT, at.toString())
            .putExtra(EXTRA_MED, slot.med.name)
            .putExtra(EXTRA_REPEAT, repeat)
        setAlarm(context, fireAt, broadcast(context, intent))
    }

    internal fun cancelFollowUp(context: Context, key: String) {
        alarms(context).cancel(broadcast(context, followUpIntent(context, key)))
    }

    private fun followUpIntent(context: Context, key: String) =
        Intent(context, ReminderReceiver::class.java)
            .setAction(ACTION_FOLLOW_UP)
            .setData(doseUri(key))

    private fun duePendingIntent(context: Context, at: LocalDateTime?): PendingIntent {
        val intent = Intent(context, ReminderReceiver::class.java).setAction(ACTION_DUE)
        if (at != null) intent.putExtra(EXTRA_AT, at.toString())
        return broadcast(context, intent)
    }

    internal fun broadcast(context: Context, intent: Intent): PendingIntent = PendingIntent.getBroadcast(
        context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    /** Distinct data per dose so each dose has its own PendingIntent (extras do not count). */
    internal fun doseUri(key: String): Uri = Uri.Builder().scheme("vnuche").authority("dose").appendPath(key).build()

    private fun setAlarm(context: Context, at: LocalDateTime, pi: PendingIntent) {
        val am = alarms(context)
        val millis = at.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        val exact = Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()
        try {
            if (exact) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pi)
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pi) // may arrive a few minutes late
        } catch (_: SecurityException) {
            // Exact-alarm access revoked between the check and the call.
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pi)
        }
    }

    private fun alarms(context: Context) = context.getSystemService(AlarmManager::class.java)
}
