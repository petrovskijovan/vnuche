package mk.vnuche.therapy

import android.content.Context
import mk.vnuche.data.Medication

/**
 * Remembers which medicines the phone has already announced, so only new therapy notifies.
 * A medicine is keyed by name, dose and times: a changed dose or schedule counts as new.
 */
internal object TherapyStore {
    private const val PREFS = "vnuche_therapy"
    private const val KEY_SEEN = "seen"

    private fun key(m: Medication) = listOf(m.name.trim(), m.dose?.trim().orEmpty(), m.times.joinToString(",")).joinToString("|")

    /**
     * Returns the medicines in [current] not seen before and stores [current] as seen.
     * The first call only records the list (no notification for therapy the phone already had).
     * Removed medicines drop out of the seen set, so adding one back later notifies again.
     */
    @Synchronized
    fun takeNew(context: Context, current: List<Medication>): List<Medication> {
        val sp = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val seen = sp.getStringSet(KEY_SEEN, null)
        sp.edit().putStringSet(KEY_SEEN, current.map(::key).toSet()).apply()
        if (seen == null) return emptyList()
        return current.filter { key(it) !in seen }
    }
}
