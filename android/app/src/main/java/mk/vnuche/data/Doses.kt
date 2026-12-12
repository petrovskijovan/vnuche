package mk.vnuche.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** One scheduled dose today: "20:00 Метформин". [key] identifies it across the app and notifications. */
data class DoseSlot(
    val date: LocalDate,
    val time: LocalTime,
    val med: Medication,
    val taken: Boolean,
) {
    val key: String get() = keyOf(date, time, med.name)

    companion object {
        fun keyOf(date: LocalDate, time: LocalTime, name: String) = "$date|${"%02d:%02d".format(time.hour, time.minute)}|$name"
    }
}

/**
 * Which doses were confirmed ("Го зедов"). Shared by the meds screen, the home reminder and the
 * notification action, so one confirmation marks the dose taken everywhere. Stays on the phone.
 * Only the last few days are kept.
 */
class DoseStore(context: Context) {
    private val sp = context.getSharedPreferences("vnuche_doses", Context.MODE_PRIVATE)
    private val _taken = MutableStateFlow(load())
    val taken: StateFlow<Set<String>> = _taken.asStateFlow()

    fun markTaken(key: String) {
        val cutoff = LocalDate.now().minusDays(KEEP_DAYS).toString()
        val next = (_taken.value + key).filter { it.substringBefore('|') >= cutoff }.toSet()
        sp.edit().putStringSet(KEY, next).apply()
        _taken.value = next
    }

    /** Re-reads storage: a notification action may have written from another component. */
    fun refresh() { _taken.value = load() }

    private fun load(): Set<String> = sp.getStringSet(KEY, emptySet())!!.toSet()

    private companion object {
        const val KEY = "taken"
        const val KEEP_DAYS = 3L
    }
}

object Doses {
    /** Today's doses only, earliest first. */
    fun today(meds: List<Medication>, date: LocalDate, taken: Set<String>): List<DoseSlot> =
        meds.filter { m -> m.days == null || date.dayOfWeek.value in m.days }
            .flatMap { m ->
                m.times.mapNotNull { t -> runCatching { LocalTime.parse(t) }.getOrNull() }
                    .map { t -> DoseSlot(date, t, m, DoseSlot.keyOf(date, t, m.name) in taken) }
            }
            .sortedBy { it.time }

    /** First dose today not yet taken (may be in the past), else null. */
    fun next(slots: List<DoseSlot>): DoseSlot? = slots.firstOrNull { !it.taken }

    /**
     * The dose the home screen shows as the amber reminder (screen 1b): from [leadMinutes] before
     * its time until it is taken, at most [graceMinutes] after. Null outside that window.
     */
    fun reminderDue(
        slots: List<DoseSlot>,
        now: LocalDateTime,
        leadMinutes: Long = 15,
        graceMinutes: Long = 60,
    ): DoseSlot? = slots.firstOrNull { s ->
        val at = s.date.atTime(s.time)
        !s.taken && !now.isBefore(at.minusMinutes(leadMinutes)) && !now.isAfter(at.plusMinutes(graceMinutes))
    }
}
