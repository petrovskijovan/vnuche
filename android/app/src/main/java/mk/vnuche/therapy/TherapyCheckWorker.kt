package mk.vnuche.therapy

import android.content.Context
import android.util.Log
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import mk.vnuche.container
import mk.vnuche.data.ApiException
import mk.vnuche.reminders.DoseSync
import mk.vnuche.reminders.ReminderScheduler
import mk.vnuche.vitals.VitalsAlertNotification
import mk.vnuche.vitals.VitalsAlerts
import java.util.concurrent.TimeUnit
import kotlin.coroutines.cancellation.CancellationException

/**
 * Checks the backend for therapy the doctor added, also while the app is closed.
 *
 * Every [INTERVAL_MINUTES] it loads /device/config, re-arms the dose reminders with the fresh list,
 * pulls the doses taken on the senior's other phones ([DoseSync]) and, when a medicine appears that the phone has not seen before, posts "Нова терапија од лекарот".
 * Results, notes and PDFs the doctor published since the last run post "Ново од лекарот" ([DoctorUpdateNotifications]).
 * Vitals alerts raised while the app is in the background post [VitalsAlertNotification].
 *
 * PeriodicWorkRequest cannot run more often than every 15 minutes, so each run enqueues the next
 * one-time run (APPEND_OR_REPLACE on one unique name). Every run returns success, because a failed
 * run would also fail the run appended to it; [start] on app launch revives a broken chain. Doze can
 * still defer a run to the next maintenance window. WorkManager keeps the chain across reboots.
 */
class TherapyCheckWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        try {
            check(applicationContext)
        } catch (e: ApiException) {
            Log.w(TAG, "therapy check failed: ${e.code}")
        } catch (e: java.io.IOException) {
            Log.w(TAG, "therapy check offline: ${e.message}")
        } catch (e: CancellationException) {
            throw e // stopped by WorkManager; it reruns this work later
        } catch (e: Exception) {
            // E.g. a config the app cannot parse. Must not fail: the next run is appended to this
            // one, and a failed run would fail the whole chain until the app is opened again.
            Log.w(TAG, "therapy check error", e)
        } finally {
            enqueue(applicationContext, ExistingWorkPolicy.APPEND_OR_REPLACE, delayMinutes = INTERVAL_MINUTES)
        }
        return Result.success()
    }

    private suspend fun check(context: Context) {
        val cfg = context.container.api.deviceConfig()
        val meds = cfg.medications
        ReminderScheduler.reschedule(context, meds)
        DoseSync.pull(context) // doses taken on the senior's other phone or by voice stop reminding here
        val added = TherapyStore.takeNew(context, meds)
        if (added.isNotEmpty()) TherapyNotifications.show(context, added)
        DoctorUpdateNotifications.notifyNew(context, cfg.doctorUpdates)
        // Vitals alerts: the open app speaks them itself (every 5 s); in the background they notify.
        if (!VitalsAlerts.foreground) VitalsAlerts.poll(context).forEach { VitalsAlertNotification.show(context, it) }
    }

    companion object {
        private const val TAG = "TherapyCheck"
        private const val WORK_NAME = "therapy-check"
        const val INTERVAL_MINUTES = 5L

        /** Starts the 5-minute chain unless one is already pending. Safe to call on every app start. */
        fun start(context: Context) = enqueue(context, ExistingWorkPolicy.KEEP, delayMinutes = 0)

        private fun enqueue(context: Context, policy: ExistingWorkPolicy, delayMinutes: Long) {
            val request = OneTimeWorkRequestBuilder<TherapyCheckWorker>()
                .setInitialDelay(delayMinutes, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(WORK_NAME, policy, request)
        }
    }
}
