package app.foreverarmoury.cooldowns

/** The game's classes, as the addon names them in small letters: each one's colour and icon. */
enum class WowClass(val color: Int, val icon: Int) {
    DRUID(0xFFFF7D0A.toInt(), R.drawable.classicon_druid),
    HUNTER(0xFFABD473.toInt(), R.drawable.classicon_hunter),
    MAGE(0xFF69CCF0.toInt(), R.drawable.classicon_mage),
    PALADIN(0xFFF58CBA.toInt(), R.drawable.classicon_paladin),
    PRIEST(0xFFFFFFFF.toInt(), R.drawable.classicon_priest),
    ROGUE(0xFFFFF569.toInt(), R.drawable.classicon_rogue),
    SHAMAN(0xFF0070DE.toInt(), R.drawable.classicon_shaman),
    WARLOCK(0xFF9482C9.toInt(), R.drawable.classicon_warlock),
    WARRIOR(0xFFC79C6E.toInt(), R.drawable.classicon_warrior);

    companion object {
        /** Null for one this app doesn't know, which is shown without an icon. */
        fun of(name: String): WowClass? = entries.find { it.name.equals(name, ignoreCase = true) }
    }
}
