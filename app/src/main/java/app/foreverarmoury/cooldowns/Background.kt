package app.foreverarmoury.cooldowns

import android.app.job.JobParameters
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import kotlin.concurrent.thread

/** A cooldown is ready. */
class AlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Sync.update(context)
}

/** Alarms are lost when the phone restarts, and wrong when its clock is changed. */
class RestartReceiver : BroadcastReceiver() {
    private val actions = setOf(Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED, Intent.ACTION_TIME_CHANGED)

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action !in actions || Store(context).code == null) return
        Sync.update(context)
        Sync.schedule(context)
    }
}

/** The check for what the PC sent. */
class SyncJob : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        thread {
            Sync.fetch(this)
            Update.announce(this)
            jobFinished(params, false)
        }
        return true
    }

    override fun onStopJob(params: JobParameters) = false
}
