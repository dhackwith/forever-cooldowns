package app.foreverarmoury.cooldowns

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Gets the cooldowns the PC sent, announces the ones that are ready, and sets the alarm for the next. */
object Sync {
    private const val SERVER = "https://ntfy.sh"
    private const val CHANNEL = "ready"
    private const val JOB = 1

    fun now() = System.currentTimeMillis() / 1000

    /** Asks ntfy for what the PC sent. Not on the main thread. True unless it is worth trying again soon. */
    fun fetch(context: Context): Boolean {
        val store = Store(context)
        val code = store.code ?: return true
        val lines = try {
            download("$SERVER/facd-$code/raw?poll=1")
        } catch (_: IOException) {
            store.problem = "Couldn't reach the server. It will try again by itself."
            return false
        }
        synchronized(this) {
            if (store.code != code) return true // paired anew meanwhile
            store.problem = null
            store.checkedAt = now()
            val old = store.snapshot
            val (line, snapshot) = Core.newest(lines) ?: return true
            if (old == null || snapshot.at > old.at) {
                store.keep(line)
                if (old == null) store.told = Core.alreadyReady(snapshot.cooldowns, now())
            }
        }
        update(context)
        return true
    }

    private fun download(url: String): List<String> {
        val http = URL(url).openConnection() as HttpURLConnection
        try {
            http.connectTimeout = 15_000
            http.readTimeout = 15_000
            http.setRequestProperty("User-Agent", "ForeverArmouryCooldowns")
            if (http.responseCode != 200) throw IOException("HTTP ${http.responseCode}")
            return http.inputStream.bufferedReader().readLines()
        } finally {
            http.disconnect()
        }
    }

    /** Announces what is ready and not yet announced, then sets the alarm for the next one. */
    @Synchronized
    fun update(context: Context) {
        val store = Store(context)
        val all = store.snapshot?.cooldowns ?: emptyList()
        val now = now()
        val told = store.told
        val due = Core.due(all, told, now + 60) // those of the same minute together
        if (due.isNotEmpty() && announce(context, due)) {
            val keys = all.map { it.key }.toSet()
            store.told = told.filterKeys { it in keys } + due.associate { it.key to it.ready }
        }
        setAlarm(context, Core.nextAlarm(all, now))
    }

    private fun setAlarm(context: Context, at: Long?) {
        val alarms = context.getSystemService(AlarmManager::class.java)
        val ring = PendingIntent.getBroadcast(
            context, 0, Intent(context, AlarmReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        if (at == null) {
            alarms.cancel(ring)
        } else if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarms.canScheduleExactAlarms()) {
            alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at * 1000, ring)
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at * 1000, ring)
        }
    }

    /** False when notifications are off, so that what is ready is announced once they are on. */
    private fun announce(context: Context, due: List<Cooldown>): Boolean {
        val lines = due.map { "${it.name} (${it.who})" }
        val text = if (due.size == 1) due[0].who else lines.joinToString(", ")
        val style = Notification.InboxStyle()
        if (due.size > 1) lines.take(7).forEach { style.addLine(it) }
        return post(context, due[0].key.hashCode(), Core.title(due), text, if (due.size > 1) style else null)
    }

    fun test(context: Context) = post(context, 0, "Mooncloth is ready", "This is a test", null)

    private fun post(context: Context, id: Int, title: String, text: String, style: Notification.Style?): Boolean {
        val notes = context.getSystemService(NotificationManager::class.java)
        notes.createNotificationChannel(
            NotificationChannel(CHANNEL, "Cooldown ready", NotificationManager.IMPORTANCE_HIGH),
        )
        if (!notes.areNotificationsEnabled()) return false
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val note = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_hourglass)
            .setColor(context.getColor(R.color.gold))
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(open)
            .setAutoCancel(true)
        if (style != null) note.setStyle(style)
        notes.notify(id, note.build())
        return true
    }

    /** Checks every 15 minutes, the least Android allows, also after a restart of the phone. */
    fun schedule(context: Context) {
        val jobs = context.getSystemService(JobScheduler::class.java)
        if (jobs.getPendingJob(JOB) != null) return
        jobs.schedule(
            JobInfo.Builder(JOB, ComponentName(context, SyncJob::class.java))
                .setPeriodic(15 * 60_000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build(),
        )
    }

    fun stop(context: Context) {
        context.getSystemService(JobScheduler::class.java).cancel(JOB)
        setAlarm(context, null)
    }
}
