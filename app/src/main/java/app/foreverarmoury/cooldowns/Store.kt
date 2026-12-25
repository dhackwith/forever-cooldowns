package app.foreverarmoury.cooldowns

import android.content.Context

/** What the app keeps between runs. */
class Store(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("cooldowns", Context.MODE_PRIVATE)

    val code: String? get() = prefs.getString("code", null)

    val snapshot: Snapshot? get() = prefs.getString("snapshot", null)?.let { Snapshot.parse(it) }

    var checkedAt: Long
        get() = prefs.getLong("checkedAt", 0)
        set(v) = prefs.edit().putLong("checkedAt", v).apply()

    var problem: String?
        get() = prefs.getString("problem", null)
        set(v) = prefs.edit().putString("problem", v).apply()

    /** The newest release GitHub is known to have. */
    var newest: Int
        get() = prefs.getInt("newest", 0)
        set(v) = prefs.edit().putInt("newest", v).apply()

    var updateCheckedAt: Long
        get() = prefs.getLong("updateCheckedAt", 0)
        set(v) = prefs.edit().putLong("updateCheckedAt", v).apply()

    /** The version not to try again by itself: the user was told of it, or Android refused it. */
    var updateTold: Int
        get() = prefs.getInt("updateTold", 0)
        set(v) = prefs.edit().putInt("updateTold", v).apply()

    var updateProblem: String?
        get() = prefs.getString("updateProblem", null)
        set(v) = prefs.edit().putString("updateProblem", v).apply()

    /** The ready time last announced for each cooldown. Each is kept as "time key". */
    var told: Map<String, Long>
        get() = prefs.getStringSet("told", emptySet())!!.associate { it.substringAfter(' ') to it.substringBefore(' ').toLong() }
        set(v) = prefs.edit().putStringSet("told", v.map { "${it.value} ${it.key}" }.toSet()).apply()

    fun pair(code: String) = prefs.edit().clear().putString("code", code).apply()

    fun unpair() = prefs.edit().clear().apply()

    fun keep(line: String) = prefs.edit().putString("snapshot", line).apply()
}
