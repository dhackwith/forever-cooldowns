package app.foreverarmoury.cooldowns

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Updates the app from its GitHub releases. Android itself refuses one that isn't signed with this app's key. */
object Update {
    private const val RELEASES = "https://github.com/dhackwith/forever-cooldowns/releases"
    private const val EVERY = 6 * 3600L

    @Volatile
    var busy = false
        private set

    /** The version to update to, or null when this is the newest known. */
    fun waiting(context: Context): Int? = Store(context).newest.takeIf { it > BuildConfig.VERSION_CODE }

    fun allowed(context: Context) = context.packageManager.canRequestPackageInstalls()

    /** Asks GitHub which release is the newest, unless it was asked lately. Not on the main thread. False when it can't be reached. */
    fun check(context: Context, now: Boolean = false): Boolean {
        val store = Store(context)
        if (!now && Sync.now() - store.updateCheckedAt in 0 until EVERY) return true
        try {
            val http = open("$RELEASES/latest")
            try {
                http.instanceFollowRedirects = false // it points to the newest release's own page
                val code = http.responseCode
                if (code !in 300..399) throw IOException("HTTP $code")
                Core.release(http.getHeaderField("Location") ?: "")?.let { store.newest = it }
            } finally {
                http.disconnect()
            }
        } catch (_: IOException) {
            return false
        }
        store.updateCheckedAt = Sync.now()
        return true
    }

    /** With the app closed: installs what is new, or says so once when Android wants the user for it. */
    fun auto(context: Context) {
        check(context)
        val version = waiting(context) ?: return
        val store = Store(context)
        if (MainActivity.shown || store.updateTold == version) return
        if (allowed(context)) {
            install(context, version)
        } else if (Sync.say(context, "An update is ready", "Open Cooldowns to install it", Intent(context, MainActivity::class.java))) {
            store.updateTold = version
        }
    }

    /** Downloads a version and hands it to Android, which answers UpdateReceiver. Not on the main thread. */
    fun install(context: Context, version: Int) {
        synchronized(this) {
            if (busy) return
            busy = true
        }
        val store = Store(context)
        val installer = context.packageManager.packageInstaller
        var id = -1
        try {
            store.updateProblem = null
            val http = open("$RELEASES/download/${Core.tag(version)}/Cooldowns.apk")
            try {
                if (http.responseCode != 200) throw IOException("HTTP ${http.responseCode}")
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(context.packageName)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                }
                id = installer.createSession(params)
                installer.openSession(id).use { session ->
                    val size = http.contentLengthLong
                    session.openWrite("app", 0, size).use { out ->
                        val copied = http.inputStream.copyTo(out)
                        if (size >= 0 && copied != size) throw IOException("Cut short")
                        session.fsync(out)
                    }
                    // Android adds its answer to the intent, so it has to be a mutable one
                    val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
                    val answer = Intent(context, UpdateReceiver::class.java).putExtra(UpdateReceiver.VERSION, version)
                    session.commit(PendingIntent.getBroadcast(context, 1, answer, PendingIntent.FLAG_UPDATE_CURRENT or mutable).intentSender)
                }
            } finally {
                http.disconnect()
            }
        } catch (e: Exception) {
            if (e !is IOException && e !is SecurityException && e !is IllegalStateException) throw e
            if (id != -1) runCatching { installer.abandonSession(id) }
            store.updateProblem = "The update couldn't be downloaded. Try again later."
        } finally {
            busy = false
        }
    }

    private fun open(url: String) = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 15_000
        readTimeout = 30_000
        setRequestProperty("User-Agent", "ForeverArmouryCooldowns")
    }
}

/** What Android says about an update. After a success the new version is already running. */
class UpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val store = Store(context)
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_SUCCESS -> store.updateProblem = null
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val ask = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (MainActivity.shown) {
                    context.startActivity(ask)
                } else if (Sync.say(context, "An update is ready", "Tap to install it", ask)) {
                    store.updateTold = intent.getIntExtra(VERSION, 0)
                }
            }
            PackageInstaller.STATUS_FAILURE_ABORTED -> store.updateTold = intent.getIntExtra(VERSION, 0) // the user said no
            else -> {
                store.updateTold = intent.getIntExtra(VERSION, 0)
                store.updateProblem = "Android didn't install the update: ${intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}"
            }
        }
    }

    companion object {
        const val VERSION = "version"
    }
}
