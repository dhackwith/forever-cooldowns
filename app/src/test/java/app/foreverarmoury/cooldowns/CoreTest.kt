package app.foreverarmoury.cooldowns

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CoreTest {
    private val line = "FACD1|1000|5000,r17187,D%C3%A9von-Grobbulus,Transmute: Arcanite;900,r18560,D%C3%A9von-Grobbulus,Mooncloth"
    private val all = Snapshot.parse(line)!!.cooldowns

    @Test
    fun readsTheWatchersMessage() {
        assertEquals(Cooldown(5000, "r17187", "Dévon-Grobbulus", "Transmute: Arcanite"), all[0])
        assertEquals("Dévon", all[0].who)
        assertEquals(Snapshot(7, emptyList()), Snapshot.parse("FACD1|7|"))
        listOf("", "hello", "FACD2|1|", "FACD1|x|", "FACD1|1|5,a", "FACD1|1|x,a,b,c").forEach { assertNull(it, Snapshot.parse(it)) }
    }

    @Test
    fun readsTheClass() {
        val cd = Snapshot.parse("FACD1|1|5,a,b,c,priest;5,a,b,c,;5,a,b,c")!!.cooldowns
        assertEquals(listOf("priest", "", ""), cd.map { it.cls })
        assertEquals(listOf(WowClass.PRIEST, null, null), cd.map { WowClass.of(it.cls) })
        assertNull(Snapshot.parse("FACD1|1|5,a,b,c,priest,x"))
    }

    @Test
    fun readsAReleasesVersion() {
        val page = "https://github.com/dhackwith/forever-cooldowns/releases"
        assertEquals(12, Core.release("$page/tag/${Core.tag(12)}"))
        listOf(page, "", "$page/tag/v2", "$page/tag/v1.0.3-beta", "$page/tag/v1.0.99999999999").forEach { assertNull(it, Core.release(it)) }
    }

    @Test
    fun takesTheNewestMessage() {
        assertEquals(1000L, Core.newest(listOf("FACD1|5|", line, "", "junk", "FACD1|999|"))!!.second.at)
        assertNull(Core.newest(listOf("junk")))
    }

    @Test
    fun announcesEachCooldownOnce() {
        val told = Core.alreadyReady(all, 1000)
        assertEquals(emptyList<Cooldown>(), Core.due(all, told, 1000))
        assertEquals(5000L, Core.nextAlarm(all, 1000))
        val due = Core.due(all, told, 5000)
        assertEquals(listOf("Transmute: Arcanite"), due.map { it.name })
        val after = told + due.associate { it.key to it.ready }
        assertEquals(emptyList<Cooldown>(), Core.due(all, after, 5001))
        // read again a little off: still the same one. Used again: a new one.
        assertEquals(0, Core.due(listOf(all[0].copy(ready = 5060)), after, 6000).size)
        assertEquals(1, Core.due(listOf(all[0].copy(ready = 9000)), after, 9000).size)
        assertNull(Core.nextAlarm(all, 5000))
    }

    @Test
    fun doesNotAnnounceOldNews() = assertEquals(0, Core.due(all, emptyMap(), 5000 + 25 * 3600).size)

    @Test
    fun takesTheCodeAsTyped() {
        assertEquals("abcdefgh23456789", Core.code(" ABCD-EFGH 2345-6789 "))
        assertNull(Core.code("ABCD"))
    }

    @Test
    fun saysTimes() {
        assertEquals(listOf("Ready", "1m", "1h 0m", "1d 23h"), listOf(0L, 20L, 3600L, 47 * 3600L).map(Core::left))
    }

    @Test
    fun darkensAColourOnlyWhereItMust() {
        assertEquals(0xFF707070.toInt(), Core.onLight(0xFFFFFFFF.toInt()))
        assertEquals(0xFF0070DE.toInt(), Core.onLight(0xFF0070DE.toInt()))
    }
}
