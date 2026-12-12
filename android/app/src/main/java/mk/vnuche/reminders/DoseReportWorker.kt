package mk.vnuche.reminders

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import mk.vnuche.container
import mk.vnuche.data.ApiException
import mk.vnuche.data.DoseSlot
import java.util.concurrent.TimeUnit

/**
 * Tells the backend a dose was taken ("Го зедов"), so the caregiver page shows which medicine.
 * Runs through WorkManager: offline, it waits for a network and retries; the backend ignores a
 * second report of the same scheduled dose. Sends only what the doctor entered plus the dose time.
 */
class DoseReportWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val medication = inputData.getString(KEY_MED) ?: return Result.failure()
        return try {
            applicationContext.container.api.reportDose(medication, inputData.getString(KEY_DOSE), inputData.getString(KEY_AT))
            Result.success()
        } catch (e: ApiException) {
            // 4xx (unpaired, revoked, bad input) will not get better by retrying.
            if (e.code in 400..499) Result.failure() else Result.retry()
        } catch (_: java.io.IOException) {
            Result.retry()
        }
    }

    companion object {
        private const val KEY_MED = "medication"
        private const val KEY_DOSE = "dose"
        private const val KEY_AT = "scheduled"

        fun enqueue(context: Context, slot: DoseSlot) {
            val at = slot.date.atTime(slot.time).toString() // "2026-12-12T08:00", phone's local time
            val request = OneTimeWorkRequestBuilder<DoseReportWorker>()
                .setInputData(workDataOf(KEY_MED to slot.med.name, KEY_DOSE to slot.med.dose, KEY_AT to at))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .build()
            // One report per dose: pressing "Го зедов" twice does not send twice.
            WorkManager.getInstance(context).enqueueUniqueWork("dose-report:${slot.key}", ExistingWorkPolicy.KEEP, request)
        }
    }
}
