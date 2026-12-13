package mk.vnuche.therapy

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import mk.vnuche.MainActivity
import mk.vnuche.data.DoctorUpdate

/**
 * "Ново од лекарот": lab results, findings, notes and PDFs the doctor published since the phone last
 * looked (/device/config `doctor_updates`). The text names only the kind, never a value; on the lock
 * screen it is a bare notice. Called by [TherapyCheckWorker] every 5 minutes and on each config load.
 */
object DoctorUpdateNotifications {
    private const val CHANNEL_ID = "doctor_updates"
    private const val NOTIFICATION_ID = 4102
    private const val TITLE = "Ново од лекарот"
    private const val PREFS = "vnuche_doctor_updates"
    private const val KEY_SEEN = "seen"

    /** Posts one notification for the updates not seen before. Safe to call from several places. */
    fun notifyNew(context: Context, current: List<DoctorUpdate>) {
        val added = takeNew(context, current)
        if (added.isNotEmpty()) show(context, added)
    }

    /**
     * Returns the updates in [current] not seen before and stores [current] as seen. The first call
     * only records the list, so an install or app update does not announce old results.
     */
    @Synchronized
    private fun takeNew(context: Context, current: List<DoctorUpdate>): List<DoctorUpdate> {
        val sp = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val seen = sp.getStringSet(KEY_SEEN, null)
        sp.edit().putStringSet(KEY_SEEN, current.map { it.id }.toSet()).apply()
        if (seen == null) return emptyList()
        return current.filter { it.id.isNotEmpty() && it.id !in seen }
    }

    private fun label(kind: String): String = when (kind) {
        "lab" -> "Нови резултати од анализи"
        "finding" -> "Нов наод"
        "note" -> "Нова порака од лекарот"
        "document" -> "Нов документ"
        else -> "Ново од лекарот"
    }

    /** "Нови резултати од анализи", "Нов наод (2)", one line per kind, then how to hear it. */
    private fun body(added: List<DoctorUpdate>): String {
        val lines = added.groupBy { label(it.kind) }.map { (text, items) ->
            if (items.size > 1) "$text (${items.size})" else text
        }
        return (lines + "Притиснете го микрофонот и прашајте ме.").joinToString("\n")
    }

    private fun ensureChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL_ID) != null) return
        val channel = NotificationChannel(CHANNEL_ID, "Ново од лекарот", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Кога лекарот ќе објави резултати, наод, порака или документ"
            enableVibration(true)
            // Even the kind of result is health data: hidden on the lock screen (see publicVersion).
            lockscreenVisibility = Notification.VISIBILITY_PRIVATE
        }
        nm.createNotificationChannel(channel)
    }

    private fun show(context: Context, added: List<DoctorUpdate>) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        ensureChannel(context)

        val open = PendingIntent.getActivity(
            context, NOTIFICATION_ID,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val text = body(added)
        val publicVersion = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(TITLE)
            .setContentText("Отклучете го телефонот")
            .build()

        val n = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(TITLE)
            .setContentText(text.lineSequence().first())
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(context).notify(NOTIFICATION_ID, n)
    }
}
