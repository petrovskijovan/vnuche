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
import mk.vnuche.data.Medication

/** "Нова терапија од лекарот": medicine names only when unlocked, a bare notice on the lock screen. */
internal object TherapyNotifications {
    private const val CHANNEL_ID = "therapy_updates"
    private const val NOTIFICATION_ID = 4101
    private const val TITLE = "Нова терапија од лекарот"

    private fun ensureChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL_ID) != null) return
        val channel = NotificationChannel(CHANNEL_ID, "Нова терапија", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Кога лекарот ќе додаде нов лек"
            enableVibration(true)
            // Medicine names are health data: hidden on the lock screen (see publicVersion).
            lockscreenVisibility = Notification.VISIBILITY_PRIVATE
        }
        nm.createNotificationChannel(channel)
    }

    /** "Метформин 500 mg (08:00, 20:00)", one line per medicine. Uses only what the doctor entered. */
    private fun line(m: Medication): String = buildString {
        append(m.name.trim())
        m.dose?.trim()?.takeIf { it.isNotEmpty() }?.let { append(" ").append(it) }
        if (m.times.isNotEmpty()) append(" (").append(m.times.joinToString(", ")).append(")")
    }

    fun show(context: Context, added: List<Medication>) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        ensureChannel(context)

        val open = PendingIntent.getActivity(
            context, NOTIFICATION_ID,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val body = added.joinToString("\n", transform = ::line)
        val publicVersion = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(TITLE)
            .setContentText("Отклучете го телефонот")
            .build()

        val n = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(TITLE)
            .setContentText(body.lineSequence().first())
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(context).notify(NOTIFICATION_ID, n)
    }
}
