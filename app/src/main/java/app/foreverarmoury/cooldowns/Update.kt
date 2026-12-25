package app.foreverarmoury.cooldowns

import android.content.Context
import android.content.Intent
import android.net.Uri
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Says when a new release is out on GitHub. The browser downloads it and Android installs it: an app that installs
 *  apps itself, even its own updates, is taken for malware by Google Play Protect. */
object Update {
    private const val RELEASES = "https://github.com/dhackwith/forever-cooldowns/releases"
    private const val EVERY = 6 * 3600L

    /** The version to update to, or null when this is the newest known. */
    fun waiting(context: Context): Int? = Store(context).newest.takeIf { it > BuildConfig.VERSION_CODE }

    fun download(version: Int) = Intent(Intent.ACTION_VIEW, Uri.parse("$RELEASES/download/${Core.tag(version)}/Cooldowns.apk"))

    /** Asks GitHub which release is the newest, unless it was asked lately. Not on the main thread. False when it can't be reached. */
    fun check(context: Context, now: Boolean = false): Boolean {
        val store = Store(context)
        if (!now && Sync.now() - store.updateCheckedAt in 0 until EVERY) return true
        try {
            val http = URL("$RELEASES/latest").openConnection() as HttpURLConnection
            try {
                http.connectTimeout = 15_000
                http.readTimeout = 15_000
                http.setRequestProperty("User-Agent", "ForeverArmouryCooldowns")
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

    /** In the background: a notification for each new release, once. */
    fun announce(context: Context) {
        check(context)
        val version = waiting(context) ?: return
        val store = Store(context)
        if (store.updateTold == version) return
        if (Sync.say(context, "Cooldowns 1.0.$version is out", "Tap to download it, then open the file to install it", download(version))) {
            store.updateTold = version
        }
    }
}
