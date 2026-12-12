package mk.vnuche

import mk.vnuche.reminders.ReminderScheduler
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDateTime

class ReminderScheduleTest {
    private val now = LocalDateTime.of(2026, 12, 12, 8, 7)

    @Test
    fun lateAlarmStillFindsDosesThatFellDueMeanwhile() {
        // The 08:00 alarm arrived at 08:07: an 08:05 dose must still be found.
        val at = LocalDateTime.of(2026, 12, 12, 8, 0)
        assertEquals(at, ReminderScheduler.searchStart(at, now))
    }

    @Test
    fun aVeryOldAlarmDoesNotReplayTheDay() {
        val at = LocalDateTime.of(2026, 12, 12, 2, 0)
        assertEquals(now, ReminderScheduler.searchStart(at, now))
    }

    @Test
    fun missingTimeStartsNow() {
        assertEquals(now, ReminderScheduler.searchStart(null, now))
    }

    @Test
    fun alarmAcrossMidnight() {
        val at = LocalDateTime.of(2026, 12, 11, 23, 50)
        val justAfter = LocalDateTime.of(2026, 12, 12, 0, 10)
        assertEquals(at, ReminderScheduler.searchStart(at, justAfter))
    }
}
