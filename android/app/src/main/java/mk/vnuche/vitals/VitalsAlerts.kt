package mk.vnuche.vitals

import android.content.Context
import android.util.Log
import mk.vnuche.container
import mk.vnuche.data.VitalsAlert

/**
 * Vitals alerts for the phone to speak (live-vitals-demo-plan.md). No FCM: the app polls
 * `GET /device/alerts` every 5 s while it is in the foreground ([mk.vnuche.home.HomeViewModel]),
 * and [mk.vnuche.therapy.TherapyCheckWorker] checks every 5 min in the background and posts
 * [VitalsAlertNotification]. The last handled id is stored, so each alert is announced once,
 * by whichever of the two sees it first.
 */
object VitalsAlerts {
    private const val TAG = "VitalsAlerts"
    private const val PREFS = "vnuche_vitals_alerts"
    private const val KEY_LAST = "last_id"

    /** Set by MainActivity (onStart/onStop): the foreground app speaks, the worker stays quiet. */
    @Volatile var foreground: Boolean = false

    /**
     * New alerts since the last call. A phone that has never polled only stores the newest id and
     * returns nothing, so old alerts are never read out. Network errors propagate (IOException).
     */
    suspend fun poll(context: Context): List<VitalsAlert> {
        val c = context.container
        if (!c.prefs.isPaired) return emptyList()
        val resp = c.api.vitalsAlerts(lastId(context).coerceAtLeast(0))
        return take(context, resp.latestId, resp.alerts)
    }

    /** [poll] that never throws. */
    suspend fun pollQuietly(context: Context): List<VitalsAlert> = try {
        poll(context)
    } catch (e: java.io.IOException) {
        Log.w(TAG, "alert poll offline: ${e.message}")
        emptyList()
    } catch (e: kotlinx.serialization.SerializationException) {
        Log.w(TAG, "alert poll: bad answer", e)
        emptyList()
    }

    private fun lastId(context: Context): Long =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getLong(KEY_LAST, -1L)

    @Synchronized
    private fun take(context: Context, latestId: Long, alerts: List<VitalsAlert>): List<VitalsAlert> {
        val sp = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val last = sp.getLong(KEY_LAST, -1L)
        val fresh = if (last < 0) emptyList() else alerts.filter { it.id > last }.sortedBy { it.id }
        val next = maxOf(last, latestId, fresh.maxOfOrNull { it.id } ?: 0L)
        if (next != last) sp.edit().putLong(KEY_LAST, next).apply()
        return fresh
    }
}
