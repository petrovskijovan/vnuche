package mk.vnuche.util

import java.text.Normalizer

/**
 * Names in the address book are written in Cyrillic ("Марко"), Macedonian Latin ("Marko",
 * "Gjorgji", "Kjiro"), Serbian/Croatian Latin ("Đorđe", "Petrović") or English spellings ("Maya").
 * The voice assistant always hears and answers in Cyrillic.
 *
 * [key] turns any of these into one plain ASCII spelling so "Ѓорѓи", "Gjorgji" and "Đorđi" compare
 * equal. [toCyrillic] writes a Latin name in Macedonian Cyrillic for speech and recognition hints.
 */
object Translit {

    private val CYR_TO_KEY = mapOf(
        'а' to "a", 'б' to "b", 'в' to "v", 'г' to "g", 'д' to "d", 'ѓ' to "g", 'е' to "e", 'ж' to "z",
        'з' to "z", 'ѕ' to "dz", 'и' to "i", 'ј' to "i", 'к' to "k", 'л' to "l", 'љ' to "l", 'м' to "m",
        'н' to "n", 'њ' to "n", 'о' to "o", 'п' to "p", 'р' to "r", 'с' to "s", 'т' to "t", 'ќ' to "k",
        'у' to "u", 'ф' to "f", 'х' to "h", 'ц' to "c", 'ч' to "c", 'џ' to "dz", 'ш' to "s",
        // Serbian and Russian letters that show up in address books
        'ђ' to "g", 'ћ' to "k", 'й' to "i", 'ё' to "e", 'э' to "e", 'ы' to "i", 'щ' to "s",
        'ю' to "iu", 'я' to "ia", 'ь' to "", 'ъ' to "", 'ѐ' to "e", 'ѝ' to "i",
    )

    /** Latin digraphs first, longest first (Macedonian, Serbo-Croatian and English spellings). */
    private val LATIN_DIGRAPHS = listOf(
        "dzh" to "dz", "tch" to "c", "dž" to "dz", "dj" to "g", "gj" to "g", "kj" to "k", "lj" to "l",
        "nj" to "n", "sh" to "s", "ch" to "c", "zh" to "z",
    )
    private val LATIN_SINGLE = mapOf(
        'č' to "c", 'ć' to "k", 'š' to "s", 'ž' to "z", 'đ' to "g", 'ǵ' to "g", 'ḱ' to "k",
        'j' to "i", 'y' to "i", 'w' to "v", 'q' to "k", 'x' to "ks",
    )

    /** One comparable ASCII spelling, lower case, letters, digits and single spaces only. */
    fun key(s: String): String {
        var t = s.lowercase()
        // Latin first, so letters produced from Cyrillic never form a Latin digraph ("сх" is not "sh").
        for ((from, to) in LATIN_DIGRAPHS) t = t.replace(from, to)
        t = buildString { for (ch in t) append(LATIN_SINGLE[ch] ?: ch.toString()) }
        t = buildString { for (ch in t) append(CYR_TO_KEY[ch] ?: ch.toString()) }
        // Any other accent (é, ö, ç...) drops to its base letter.
        t = Normalizer.normalize(t, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")
        t = t.replace(Regex("[^a-z0-9]+"), " ").trim()
        return t.replace(Regex("([a-z])\\1+"), "$1") // "Anna" ~ "Ана"
    }

    fun hasLatin(s: String) = s.any { it in 'a'..'z' || it in 'A'..'Z' || it in "čćšžđČĆŠŽĐ" }
    private fun hasCyrillic(s: String) = s.any { it in 'Ѐ'..'ӿ' }

    private val LATIN_TO_CYR_DIGRAPHS = listOf(
        "dzh" to "џ", "dž" to "џ", "gj" to "ѓ", "dj" to "ѓ", "kj" to "ќ", "lj" to "љ", "nj" to "њ",
        "sh" to "ш", "ch" to "ч", "zh" to "ж", "dz" to "ѕ",
    )
    private val LATIN_TO_CYR = mapOf(
        'a' to "а", 'b' to "б", 'c' to "ц", 'd' to "д", 'e' to "е", 'f' to "ф", 'g' to "г", 'h' to "х",
        'i' to "и", 'j' to "ј", 'k' to "к", 'l' to "л", 'm' to "м", 'n' to "н", 'o' to "о", 'p' to "п",
        'q' to "к", 'r' to "р", 's' to "с", 't' to "т", 'u' to "у", 'v' to "в", 'w' to "в", 'x' to "кс",
        'y' to "ј", 'z' to "з", 'č' to "ч", 'ć' to "ќ", 'š' to "ш", 'ž' to "ж", 'đ' to "ѓ",
    )

    /** "Gjorgji Petrović" -> "Ѓорѓи Петровиќ". Cyrillic or mixed names are returned unchanged. */
    fun toCyrillic(s: String): String {
        if (!hasLatin(s) || hasCyrillic(s)) return s
        return Regex("\\p{L}+").replace(s) { m ->
            val word = m.value
            var t = word.lowercase()
            for ((from, to) in LATIN_TO_CYR_DIGRAPHS) t = t.replace(from, to)
            t = buildString { for (ch in t) append(LATIN_TO_CYR[ch] ?: ch.toString()) }
            if (word.first().isUpperCase()) t.replaceFirstChar { it.uppercaseChar() } else t
        }
    }
}
