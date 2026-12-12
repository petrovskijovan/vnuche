package mk.vnuche.home

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import androidx.core.content.ContextCompat
import mk.vnuche.data.Contact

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
        context.startActivity(Intent(action, Uri.parse("tel:$phone")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /**
     * Finds contacts the senior meant. Matches the nickname or label, ignoring case and
     * possessive filler ("ќерка ми" ~ "ќерката", "Марко синот" ~ Марко + label синот).
     */
    fun resolve(spoken: String, contacts: List<Contact>): List<Contact> {
        val words = norm(spoken).split(" ").filter { it.length >= 3 && it !in FILLER }
        if (words.isEmpty()) return emptyList()
        val scored = contacts.map { c ->
            val hay = norm("${c.nickname} ${c.label.orEmpty()}")
            c to words.count { w -> hay.contains(w.take(4)) }
        }.filter { it.second > 0 }
        val best = scored.maxOfOrNull { it.second } ?: return emptyList()
        return scored.filter { it.second == best }.map { it.first }
    }

    private val FILLER = setOf("ајде", "јави", "викни", "на", "ми", "му", "ѝ", "го", "ја")
    private fun norm(s: String) = s.lowercase().replace(Regex("[^\\p{L}\\p{N}\\s]"), " ").replace(Regex("\\s+"), " ").trim()
}
