package app.foreverarmoury.cooldowns

import java.net.URLDecoder

/** What the app decides, with no Android in it. Times are seconds since 1970. */
data class Cooldown(val ready: Long, val id: String, val character: String, val name: String, val cls: String = "") {
    val key get() = "$character|$id"

    /** "Devon" of "Devon-Grobbulus". */
    val who get() = character.substringBefore('-')
}

data class Snapshot(val at: Long, val cooldowns: List<Cooldown>) {
    companion object {
        /** The watcher's message, FACD1|when|ready,id,character,name,class;... or null for anything else. The class came later. */
        fun parse(line: String): Snapshot? {
            val parts = line.trim().split('|')
            if (parts.size != 3 || parts[0] != "FACD1") return null
            val at = parts[1].toLongOrNull() ?: return null
            val list = parts[2].split(';').filter { it.isNotEmpty() }.map { entry ->
                val f = entry.split(',')
                if (f.size !in 4..5) return null
                Cooldown(f[0].toLongOrNull() ?: return null, text(f[1]), text(f[2]), text(f[3]), text(f.getOrElse(4) { "" }))
            }
            return Snapshot(at, list)
        }

        private fun text(s: String) = try {
            URLDecoder.decode(s, "UTF-8")
        } catch (_: IllegalArgumentException) {
            s
        }
    }
}

object Core {
    const val CODE_LENGTH = 16

    /** A cooldown read again can differ by this much; one that was used again differs by its whole length. */
    private const val SAME = 600L

    /** A cooldown that was ready longer ago than this is shown but no longer announced. */
    private const val LATE = 24 * 3600L

    /** The code as typed, without dashes and spaces, or null when it can't be one. */
    fun code(typed: String): String? =
        typed.lowercase().filter { it.isLetterOrDigit() }
            .takeIf { c -> c.length == CODE_LENGTH && c.all { it in 'a'..'z' || it in '0'..'9' } }

    fun newest(lines: List<String>): Pair<String, Snapshot>? =
        lines.mapNotNull { line -> Snapshot.parse(line)?.let { line to it } }.maxByOrNull { it.second.at }

    /** What to announce now. told: the ready time last announced for each cooldown. */
    fun due(all: List<Cooldown>, told: Map<String, Long>, now: Long): List<Cooldown> =
        all.filter { it.ready <= now && it.ready > now - LATE && it.ready > (told[it.key] ?: 0L) + SAME }
            .sortedBy { it.ready }

    /** What counts as announced from the start: a new pairing shouldn't announce what was ready before it. */
    fun alreadyReady(all: List<Cooldown>, now: Long): Map<String, Long> =
        all.filter { it.ready <= now }.associate { it.key to it.ready }

    fun nextAlarm(all: List<Cooldown>, now: Long): Long? = all.map { it.ready }.filter { it > now }.minOrNull()

    fun left(seconds: Long): String {
        val minutes = (seconds + 59) / 60
        val (d, h, m) = Triple(minutes / 1440, minutes % 1440 / 60, minutes % 60)
        return when {
            seconds <= 0 -> "Ready"
            d > 0 -> "${d}d ${h}h"
            h > 0 -> "${h}h ${m}m"
            else -> "${m}m"
        }
    }

    fun ago(seconds: Long): String = when {
        seconds < 90 -> "just now"
        seconds < 5400 -> "${seconds / 60} min ago"
        seconds < 172800 -> "${(seconds + 1800) / 3600} hours ago"
        else -> "${seconds / 86400} days ago"
    }

    /** The version of a release's address, .../releases/tag/v1.0.7 */
    fun release(address: String): Int? = Regex("/releases/tag/v1\\.0\\.(\\d{1,6})$").find(address)?.groupValues?.get(1)?.toInt()

    fun tag(version: Int) = "v1.0.$version"

    fun title(due: List<Cooldown>): String =
        if (due.size == 1) "${due[0].name} is ready" else "${due.size} cooldowns are ready"

    /** A class colour as it can be read on a light background: the same hue, darker as far as it needs to be. */
    fun onLight(color: Int): Int {
        fun part(shift: Int) = color shr shift and 255
        var by = 1.0
        fun light(shift: Int) = Math.pow(part(shift) * by / 255, 2.2)
        while (0.2126 * light(16) + 0.7152 * light(8) + 0.0722 * light(0) > 0.18) by -= 0.02
        return 255 shl 24 or ((part(16) * by).toInt() shl 16) or ((part(8) * by).toInt() shl 8) or (part(0) * by).toInt()
    }
}
