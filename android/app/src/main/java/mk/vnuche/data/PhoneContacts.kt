package mk.vnuche.data

import android.Manifest
import android.content.ContentResolver
import android.content.Context
import android.content.pm.PackageManager
import android.os.Bundle
import android.provider.CallLog
import android.provider.ContactsContract
import android.util.Log
import androidx.core.content.ContextCompat
import kotlin.math.exp

/**
 * The phone's own address book, ranked by how often and how recently the senior called or was
 * called by each person (call log, last 90 days). Used to show "Често" tiles and to resolve voice
 * calls to people the caregiver did not add.
 *
 * Privacy: numbers and the call log never leave the phone. Only the display names of the "Често"
 * tiles on screen go with each /voice turn (ASR hints and LLM contacts, not stored); the model
 * returns the name as spoken and the phone matches it to a number here.
 *
 * Every read checks its permission first and returns empty/null without it.
 */
object PhoneContacts {

    /** A contact plus its call score (0 = never called in the window). Sorted best first. */
    data class Ranked(val contact: Contact, val score: Double)

    private const val TAG = "PhoneContacts"
    private const val WINDOW_DAYS = 90
    private const val HALF_LIFE_DAYS = 14.0
    private const val MAX_CALLS = 1000

    /** All address-book entries with a number, ranked; empty without READ_CONTACTS. Call off the main thread. */
    fun load(context: Context): List<Ranked> {
        val cr = context.contentResolver
        val calls = if (granted(context, Manifest.permission.READ_CALL_LOG)) callScores(cr) else emptyMap()
        val book = if (granted(context, Manifest.permission.READ_CONTACTS)) addressBook(cr) else emptyList()
        return book.map { (c, starred) ->
            Ranked(c, (calls[key(c.phone)] ?: 0.0) + if (starred) 1.0 else 0.0)
        }.sortedWith(compareByDescending<Ranked> { it.score }.thenBy { it.contact.nickname })
    }

    /**
     * The newest call of the asked kind from the call log, for "кој ме барал" / "врати повик".
     * [which]: "missed" (missed or rejected), "incoming" (answered), anything else = the last call.
     * The name is the call log's cached name, or empty for an unknown number (the caller then looks
     * the number up in the address book). Null without READ_CALL_LOG or when no such call exists.
     */
    fun lastCall(context: Context, which: String): Contact? {
        if (!granted(context, Manifest.permission.READ_CALL_LOG)) return null
        val types = when (which) {
            "missed" -> setOf(CallLog.Calls.MISSED_TYPE, CallLog.Calls.REJECTED_TYPE)
            "incoming" -> setOf(CallLog.Calls.INCOMING_TYPE)
            else -> setOf(CallLog.Calls.INCOMING_TYPE, CallLog.Calls.OUTGOING_TYPE, CallLog.Calls.MISSED_TYPE,
                CallLog.Calls.REJECTED_TYPE)
        }
        val args = Bundle().apply {
            putStringArray(ContentResolver.QUERY_ARG_SORT_COLUMNS, arrayOf(CallLog.Calls.DATE))
            putInt(ContentResolver.QUERY_ARG_SORT_DIRECTION, ContentResolver.QUERY_SORT_DIRECTION_DESCENDING)
            putInt(ContentResolver.QUERY_ARG_LIMIT, 50)
        }
        return runCatching {
            context.contentResolver.query(
                CallLog.Calls.CONTENT_URI,
                arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.TYPE, CallLog.Calls.CACHED_NAME),
                args, null,
            )?.use { cur ->
                while (cur.moveToNext()) {
                    val number = cur.getString(0)?.trim().orEmpty()
                    if (cur.getInt(1) !in types || key(number).length < 6) continue // hidden or private numbers
                    val name = cur.getString(2)?.trim().orEmpty()
                    return@use Contact(nickname = name, phone = number, fromPhone = true)
                }
                null
            }
        }.onFailure { Log.w(TAG, "call log unavailable", it) }.getOrNull()
    }

    /** Last 8 digits: matches "+38970111222", "070 111 222" and "70111222" as one number. */
    fun key(phone: String): String = phone.filter(Char::isDigit).takeLast(8)

    private fun granted(context: Context, p: String) =
        ContextCompat.checkSelfPermission(context, p) == PackageManager.PERMISSION_GRANTED

    /** Each call adds a weight that halves every two weeks; answered or outgoing calls count more. */
    private fun callScores(cr: ContentResolver): Map<String, Double> {
        val now = System.currentTimeMillis()
        val since = now - WINDOW_DAYS * 86_400_000L
        val args = Bundle().apply {
            putString(ContentResolver.QUERY_ARG_SQL_SELECTION, "${CallLog.Calls.DATE} > ?")
            putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, arrayOf(since.toString()))
            putStringArray(ContentResolver.QUERY_ARG_SORT_COLUMNS, arrayOf(CallLog.Calls.DATE))
            putInt(ContentResolver.QUERY_ARG_SORT_DIRECTION, ContentResolver.QUERY_SORT_DIRECTION_DESCENDING)
            putInt(ContentResolver.QUERY_ARG_LIMIT, MAX_CALLS)
        }
        val out = HashMap<String, Double>()
        runCatching {
            cr.query(
                CallLog.Calls.CONTENT_URI,
                arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.DATE, CallLog.Calls.TYPE, CallLog.Calls.DURATION),
                args, null,
            )?.use { cur ->
                while (cur.moveToNext()) {
                    val number = cur.getString(0) ?: continue
                    val ageDays = (now - cur.getLong(1)) / 86_400_000.0
                    val type = cur.getInt(2)
                    val talked = cur.getLong(3) > 0
                    val weight = when {
                        type == CallLog.Calls.OUTGOING_TYPE -> 1.0
                        talked -> 0.8
                        else -> 0.3 // missed or rejected
                    }
                    val k = key(number)
                    if (k.length >= 6) out[k] = (out[k] ?: 0.0) + weight * exp(-ageDays * Math.log(2.0) / HALF_LIFE_DAYS)
                }
            }
        }.onFailure { Log.w(TAG, "call log unavailable", it) }
        return out
    }

    /** One entry per person with a phone number (their primary number if marked). */
    private fun addressBook(cr: ContentResolver): List<Pair<Contact, Boolean>> {
        val byId = LinkedHashMap<Long, Triple<String, String, Boolean>>()
        val primary = HashSet<Long>()
        runCatching {
            cr.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(
                    ContactsContract.CommonDataKinds.Phone.CONTACT_ID,
                    ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME_PRIMARY,
                    ContactsContract.CommonDataKinds.Phone.NUMBER,
                    ContactsContract.CommonDataKinds.Phone.STARRED,
                    ContactsContract.CommonDataKinds.Phone.IS_SUPER_PRIMARY,
                ),
                null, null, null,
            )?.use { cur ->
                while (cur.moveToNext()) {
                    val id = cur.getLong(0)
                    val name = cur.getString(1)?.trim().orEmpty()
                    val number = cur.getString(2)?.trim().orEmpty()
                    if (name.isEmpty() || key(number).length < 6) continue
                    val isPrimary = cur.getInt(4) == 1
                    if (id !in byId || (isPrimary && id !in primary)) {
                        byId[id] = Triple(name, number, cur.getInt(3) == 1)
                        if (isPrimary) primary += id
                    }
                }
            }
        }.onFailure { Log.w(TAG, "contacts unavailable", it) }
        return byId.values.map { (name, number, starred) -> Contact(nickname = name, phone = number, fromPhone = true) to starred }
    }
}
