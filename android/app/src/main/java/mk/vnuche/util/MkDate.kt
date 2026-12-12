package mk.vnuche.util

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** Macedonian date words without relying on the device having an mk locale. */
object MkDate {
    private val days = listOf("Понеделник", "Вторник", "Среда", "Четврток", "Петок", "Сабота", "Недела")
    private val months = listOf(
        "јануари", "февруари", "март", "април", "мај", "јуни",
        "јули", "август", "септември", "октомври", "ноември", "декември",
    )

    fun dayName(d: DayOfWeek): String = days[d.value - 1]

    /** "Среда, 10 декември" */
    fun longDate(d: LocalDate): String = "${dayName(d.dayOfWeek)}, ${d.dayOfMonth} ${months[d.monthValue - 1]}"

    /** "12 декември" (top bar: no weekday) */
    fun shortDate(d: LocalDate): String = "${d.dayOfMonth} ${months[d.monthValue - 1]}"

    fun clock(t: LocalTime): String = "%02d:%02d".format(t.hour, t.minute)

    fun greeting(now: LocalDateTime, addressAs: String?): String {
        val part = when (now.hour) {
            in 5..10 -> "Добро утро"
            in 11..17 -> "Добар ден"
            else -> "Добра вечер"
        }
        return if (addressAs.isNullOrBlank()) "$part." else "$part, $addressAs."
    }
}
