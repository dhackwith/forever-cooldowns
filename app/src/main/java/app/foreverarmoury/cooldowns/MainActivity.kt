package app.foreverarmoury.cooldowns

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.NotificationManager
import android.content.Intent
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import kotlin.concurrent.thread

class MainActivity : Activity() {
    companion object {
        /** On screen now. */
        @Volatile
        var shown = false
            private set
    }

    private val ink = 0xFFF1E8D6.toInt()
    private val dim = 0xFFA89C86.toInt()
    private val gold = 0xFFE8B84A.toInt()
    private val panel = 0xFF2B2416.toInt()
    private val dark = 0xFF17130C.toInt()

    private lateinit var store: Store
    private lateinit var page: LinearLayout
    private val clock = Handler(Looper.getMainLooper())
    private var checking = false

    private val tick = object : Runnable {
        override fun run() {
            if (store.code != null) draw() // not while a code is being typed
            clock.postDelayed(this, 30_000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = Store(this)
        page = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            clipToPadding = false
            setPadding(dp(20), dp(20), dp(20), dp(20)) // older Androids keep the bars clear themselves
            addView(page, MATCH_PARENT, WRAP_CONTENT)
        }
        scroll.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                v.setPadding(bars.left + dp(20), bars.top + dp(20), bars.right + dp(20), bars.bottom + dp(20))
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(dp(20), insets.systemWindowInsetTop + dp(20), dp(20), insets.systemWindowInsetBottom + dp(20))
            }
            insets
        }
        setContentView(scroll)
        draw()
        if (store.code != null) Sync.schedule(this)
    }

    override fun onResume() {
        super.onResume()
        shown = true
        clock.post(tick)
        check()
        checkUpdate()
    }

    override fun onPause() {
        shown = false
        clock.removeCallbacks(tick)
        super.onPause()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        thread { Sync.update(applicationContext) }
        draw()
    }

    private fun check() {
        if (store.code == null || checking) return
        checking = true
        thread {
            Sync.fetch(applicationContext)
            Sync.update(applicationContext)
            runOnUiThread {
                checking = false
                if (!isDestroyed) draw()
            }
        }
    }

    private fun checkUpdate(asked: Boolean = false) {
        thread {
            val reached = Update.check(applicationContext, now = asked)
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                if (store.code != null) draw()
                if (asked && !reached) Toast.makeText(this, "Couldn't reach GitHub", Toast.LENGTH_LONG).show()
                if (asked && reached && Update.waiting(this) == null) Toast.makeText(this, "This is the newest version", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun update(version: Int) {
        if (!Update.allowed(this)) return allowUpdates()
        Toast.makeText(this, "Updating…", Toast.LENGTH_LONG).show()
        thread {
            Update.install(applicationContext, version)
            runOnUiThread { if (!isDestroyed) draw() }
        }
    }

    private fun allowUpdates() =
        startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))

    private fun draw() {
        page.removeAllViews()
        say("Cooldowns", 28f, ink, bold = true)
        if (store.code == null) drawPairing() else drawList()
    }

    private fun drawPairing() {
        say("Open Forever Armoury Cooldowns on your PC and type its pairing code here. You only do this once.", 16f, dim, top = 8)
        val field = EditText(this).apply {
            hint = "XXXX-XXXX-XXXX-XXXX"
            textSize = 20f
            setTextColor(ink)
            setHintTextColor(dim)
            typeface = Typeface.MONOSPACE
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        }
        page.addView(field, box(top = 24))
        button("Pair", main = true) {
            val code = Core.code(field.text.toString())
            if (code == null) {
                field.error = "The code has 16 letters and numbers"
            } else {
                store.pair(code)
                Sync.schedule(this)
                draw()
                check()
                askForNotifications()
            }
        }
    }

    private fun drawList() {
        val now = Sync.now()
        val snapshot = store.snapshot
        say(
            when {
                store.problem != null -> store.problem!!
                snapshot != null -> "PC last sent ${Core.ago(now - snapshot.at)}"
                checking -> "Checking…"
                else -> "Nothing from your PC yet. Check that its window says Sent, and that the code is the same."
            },
            14f, dim, top = 4,
        )
        drawUpdate()
        drawFixes()

        val all = snapshot?.cooldowns ?: emptyList()
        val (ready, running) = all.partition { it.ready <= now }
        section("Ready", ready.sortedByDescending { it.ready }, now)
        section("Running", running.sortedBy { it.ready }, now)
        if (snapshot != null && all.isEmpty()) {
            say("No cooldowns running. Use one in game, then log out or /reload.", 16f, ink, top = 24)
        }

        button("Check now", main = true) { check(); draw() }
        button("Send a test notification") {
            if (!Sync.test(this)) askForNotifications()
        }
        button("Check for an update") { checkUpdate(asked = true) }
        button("Pair with another code") {
            AlertDialog.Builder(this)
                .setMessage("Remove this pairing? You'll need the code from your PC to pair again.")
                .setPositiveButton("Remove") { _, _ ->
                    store.unpair()
                    Sync.stop(this)
                    draw()
                }
                .setNegativeButton("Cancel", null)
                .show()
        }
        say("Version ${BuildConfig.VERSION_NAME}", 13f, dim, top = 16)
    }

    private fun drawUpdate() {
        val version = Update.waiting(this) ?: return
        say(store.updateProblem ?: "Version 1.0.$version is out.", 14f, gold, top = 16)
        button("Update") { update(version) }
    }

    /** What the phone's settings stand in the way of. */
    @SuppressLint("BatteryLife")
    private fun drawFixes() {
        if (!getSystemService(NotificationManager::class.java).areNotificationsEnabled()) {
            say("Notifications are off, so you won't be told when a cooldown is ready.", 14f, gold, top = 16)
            button("Turn on notifications") { askForNotifications() }
        }
        if (!getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) {
            say("Android may stop checking for new cooldowns if you don't open the app for a while.", 14f, gold, top = 16)
            button("Allow background checks") {
                startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
            }
        }
        if (!Update.allowed(this)) {
            say("The app can keep itself up to date if you let it install its updates.", 14f, gold, top = 16)
            button("Allow updates") { allowUpdates() }
        }
    }

    private fun askForNotifications() {
        val enabled = getSystemService(NotificationManager::class.java).areNotificationsEnabled()
        if (enabled) return
        val permission = Manifest.permission.POST_NOTIFICATIONS
        val asked = getPreferences(MODE_PRIVATE)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            (!asked.getBoolean("asked", false) || shouldShowRequestPermissionRationale(permission))
        ) {
            asked.edit().putBoolean("asked", true).apply()
            requestPermissions(arrayOf(permission), 1)
        } else {
            Toast.makeText(this, "Turn on notifications for Cooldowns", Toast.LENGTH_LONG).show()
            startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
        }
    }

    // ---- drawing ----
    private fun section(title: String, list: List<Cooldown>, now: Long) {
        if (list.isEmpty()) return
        say(title, 14f, gold, bold = true, top = 24)
        for (cd in list) {
            val row = LinearLayout(this).apply {
                gravity = Gravity.CENTER_VERTICAL
                background = rounded(panel)
                setPadding(dp(16), dp(12), dp(16), dp(12))
            }
            val cls = WowClass.of(cd.cls)
            if (cls != null) {
                val icon = ImageView(this).apply {
                    setImageResource(cls.icon)
                    background = rounded(panel, 6)
                    clipToOutline = true
                }
                row.addView(icon, LinearLayout.LayoutParams(dp(40), dp(40)).apply { marginEnd = dp(12) })
            }
            val names = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            names.addView(label(cd.name, 16f, ink))
            names.addView(label(cd.character, 14f, cls?.color ?: dim, bold = cls != null))
            row.addView(names, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            val left = label(Core.left(cd.ready - now), 16f, if (cd.ready <= now) gold else ink, bold = true)
            left.setPadding(dp(12), 0, 0, 0)
            row.addView(left)
            page.addView(row, box(top = 8))
        }
    }

    private fun label(value: String, size: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = value
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    private fun say(value: String, size: Float, color: Int, bold: Boolean = false, top: Int = 0) =
        page.addView(label(value, size, color, bold), box(top))

    private fun button(value: String, main: Boolean = false, does: (View) -> Unit) {
        val b = Button(this).apply {
            text = value
            isAllCaps = false
            textSize = 16f
            minHeight = dp(48)
            setTextColor(if (main) dark else ink)
            background = rounded(if (main) gold else panel)
            stateListAnimator = null
            setOnClickListener(does)
        }
        page.addView(b, box(top = if (main) 28 else 10))
    }

    private fun rounded(color: Int, corner: Int = 12) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(corner).toFloat()
    }

    private fun box(top: Int) = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(top) }

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
}
