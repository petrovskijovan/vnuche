package mk.vnuche

import mk.vnuche.data.Contact
import mk.vnuche.home.PhoneActions
import mk.vnuche.util.Translit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ContactMatchTest {

    @Test
    fun keyIgnoresAlphabetAndSpelling() {
        val same = listOf(
            listOf("Марко", "Marko"),
            listOf("Ѓорѓи", "Gjorgji", "Đorđi", "Djordji"),
            listOf("Петровиќ", "Petrović", "Petrovikj"),
            listOf("Јован", "Jovan", "Yovan"),
            listOf("Маја", "Maja", "Maya"),
            listOf("Љубица", "Ljubica"),
            listOf("Шушиќ", "Šušić", "Shushikj"),
            listOf("Чедо", "Čedo", "Chedo"),
            listOf("Ана", "Anna", "Ана"),
            listOf("Џемаил", "Džemail", "Dzhemail"),
            listOf("Мичел", "Mitchell", "Michel"), // "tch" is matched before "ch"
        )
        for (group in same) {
            val keys = group.map(Translit::key).toSet()
            assertEquals("$group -> $keys", 1, keys.size)
        }
        assertEquals("shema", Translit.key("Схема").replace("sh", "sh")) // Cyrillic сх stays two letters
    }

    @Test
    fun latinNamesWrittenInCyrillic() {
        assertEquals("Ѓорѓи Петровиќ", Translit.toCyrillic("Gjorgji Petrović"))
        assertEquals("Љубица Шушиќ", Translit.toCyrillic("Ljubica Shushikj"))
        assertEquals("Марко", Translit.toCyrillic("Марко"))
        assertEquals("Џон", Translit.toCyrillic("Dzhon"))
    }

    private fun c(nickname: String, label: String? = null, phone: String = "070000000") =
        Contact(nickname = nickname, label = label, phone = phone)

    @Test
    fun spokenCyrillicFindsLatinContact() {
        val book = listOf(c("Gjorgji Petrovski"), c("Marija Stojanovska"), c("Petar Komšija"), c("Ana"))
        assertEquals(listOf(book[0]), PhoneActions.resolve("Ѓорѓи", book))
        assertEquals(listOf(book[1]), PhoneActions.resolve("Марија Стојановска", book))
        assertEquals(listOf(book[2]), PhoneActions.resolve("Петар комшијата", book))
        assertEquals(listOf(book[3]), PhoneActions.resolve("Ана", book))
    }

    @Test
    fun spokenLatinFindsCyrillicContact() {
        val book = listOf(c("Јован Петровски"), c("Љупчо"))
        assertEquals(listOf(book[0]), PhoneActions.resolve("Jovan", book))
        assertEquals(listOf(book[1]), PhoneActions.resolve("Ljupčo", book))
    }

    @Test
    fun familyNicknamesAndLabelsStillWork() {
        val family = listOf(c("ќерка ми", "Марија"), c("Марко", "синот"), c("Марко", "соседот"))
        assertEquals(listOf(family[0]), PhoneActions.resolve("ќерка ми", family))
        assertEquals(listOf(family[1]), PhoneActions.resolve("Марко синот", family))
        assertEquals(listOf(family[1], family[2]), PhoneActions.resolve("Марко", family))
        assertTrue(PhoneActions.resolve("Стефан", family).isEmpty())
        assertTrue(PhoneActions.resolve("ми", family).isEmpty())
    }
}
