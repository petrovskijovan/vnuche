package mk.vnuche.home

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.telephony.SmsManager
import android.util.Log
import androidx.core.content.ContextCompat
import mk.vnuche.data.Contact
import mk.vnuche.util.Translit

/** Executes phone actions. Everything here runs only after the senior confirmed or a countdown ran out. */
object PhoneActions {

    /**
     * GSM call. Falls back to the dialer (one more tap) if CALL_PHONE is not granted.
     * TODO(B13): Viber/WhatsApp per contact.preferredChannel, after spike A4.
     */
    fun call(context: Context, phone: String) {
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.CALL_PHONE) ==
            PackageManager.PERMISSION_GRANTED
        val action = if (granted) Intent.ACTION_CALL else Intent.ACTION_DIAL
        // fromParts encodes '#' and other characters that Uri.parse("tel:...") would cut off.
        val intent = Intent(action, Uri.fromParts("tel", phone, null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            Log.w("PhoneActions", "no app can place calls", e) // e.g. a tablet without telephony
        }
    }

    /**
     * Sends an SMS (split into parts if long). Voice only: runs after the senior heard the message
     * read back and said "да". Returns false when SEND_SMS is not granted or sending failed.
     */
    fun sendSms(context: Context, phone: String, text: String): Boolean {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED) {
            return false
        }
        return runCatching {
            val sms = if (Build.VERSION.SDK_INT >= 31) {
                context.getSystemService(SmsManager::class.java)
            } else {
                @Suppress("DEPRECATION") SmsManager.getDefault()
            }
            sms.sendMultipartTextMessage(phone, null, sms.divideMessage(text), null, null)
        }.isSuccess
    }

    /**
     * Finds contacts the senior meant. Matches the nickname or label, ignoring case, possessive filler
     * ("ќерка ми" ~ "ќерката", "Марко синот" ~ Марко + label синот) and the alphabet: the model says
     * "Ѓорѓи Петровиќ", the address book may say "Gjorgji Petrovic" or "Đorđi Petrović" ([Translit.key]).
     * Contacts matching more of the spoken words win; whole-word matches beat partial ones.
     */
    fun resolve(spoken: String, contacts: List<Contact>): List<Contact> {
        val words = spoken.lowercase().replace(Regex("[^\\p{L}\\p{N}\\s]"), " ").split(Regex("\\s+"))
            .filter { it !in FILLER }
            .flatMap { Translit.key(it).split(" ") }
            .filter { it.length >= 3 }
        if (words.isEmpty()) return emptyList()
        val scored = contacts.map { c ->
            val hay = Translit.key("${c.nickname} ${c.label.orEmpty()}").split(" ").filter { it.isNotEmpty() }
            c to words.sumOf { w -> wordScore(w, hay) }
        }.filter { it.second > 0 }
        val best = scored.maxOfOrNull { it.second } ?: return emptyList()
        return scored.filter { it.second == best }.map { it.first }
    }

    /** 3 = same word, 2 = same start ("kerka" ~ "kerkata"), 1 = inside another word, 0 = no match. */
    private fun wordScore(w: String, hay: List<String>): Int = when {
        hay.any { it == w } -> 3
        hay.any { h -> h.length >= 3 && (h.startsWith(w.take(4)) || w.startsWith(h.take(4))) } -> 2
        hay.any { it.contains(w.take(4)) } -> 1
        else -> 0
    }

    private val FILLER = setOf("ајде", "јави", "викни", "на", "ми", "му", "ѝ", "и", "го", "ја", "се", "до", "порака", "пиши")
}
