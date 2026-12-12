package mk.vnuche.reminders

import android.Manifest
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
import mk.vnuche.data.DoseSlot
import mk.vnuche.util.MkDate

/** The "Време е за лек" notification: high-importance channel, two big Macedonian actions. */
internal object ReminderNotifications {
    private const val CHANNEL_ID = "dose_reminders"
    private const val TITLE = "Време е за лек"

    private fun ensureChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL_ID) != null) return
        val channel = NotificationChannel(CHANNEL_ID, "Потсетници за лекови", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Потсетник кога е време да се земе лек"
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 600, 300, 600, 300, 600)
            // Medicine names are health data: hidden on the lock screen until unlocked (see publicVersion).
            lockscreenVisibility = android.app.Notification.VISIBILITY_PRIVATE
        }
        nm.createNotificationChannel(channel)
    }

    /** "20:00 · Метформин (за шеќер) · 1 апче". Uses only what the doctor entered. */
    fun text(slot: DoseSlot): String = buildList {
        add(MkDate.clock(slot.time))
        val purpose = slot.med.purpose?.trim().orEmpty()
        add(if (purpose.isEmpty()) slot.med.name else "${slot.med.name} ($purpose)")
        slot.med.dose?.trim()?.takeIf { it.isNotEmpty() }?.let { add(it) }
    }.joinToString(" · ")

    /**
     * Posts (or re-posts) the reminder for [slot]. Each post alerts again with sound and vibration,
     * which is how the 15-minute repeat makes itself heard.
     */
    fun show(context: Context, slot: DoseSlot) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        ensureChannel(context)

        val id = notificationId(slot.key)
        val open = PendingIntent.getActivity(
            context, id,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val body = text(slot)
        val publicVersion = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(TITLE)
            .setContentText("Отклучете го телефонот")
            .build()

        val n = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(TITLE)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion)
            .setContentIntent(open)
            .setAutoCancel(true)
            .setOnlyAlertOnce(false)
            .addAction(0, "Го зедов", action(context, ReminderScheduler.ACTION_TAKEN, slot))
            .addAction(0, "Потсети ме за 10 мин", action(context, ReminderScheduler.ACTION_SNOOZE, slot))
            .build()
        NotificationManagerCompat.from(context).notify(id, n)
    }

    fun cancel(context: Context, key: String) {
        NotificationManagerCompat.from(context).cancel(notificationId(key))
    }

    private fun action(context: Context, action: String, slot: DoseSlot): PendingIntent {
        val intent = Intent(context, ReminderReceiver::class.java)
            .setAction(action)
            .setData(ReminderScheduler.doseUri(slot.key))
            .putExtra(ReminderScheduler.EXTRA_AT, slot.date.atTime(slot.time).toString())
            .putExtra(ReminderScheduler.EXTRA_MED, slot.med.name)
        return ReminderScheduler.broadcast(context, intent)
    }

    private fun notificationId(key: String) = key.hashCode()
}
