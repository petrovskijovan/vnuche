package mk.vnuche

import android.Manifest
import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import mk.vnuche.data.PhoneContacts
import mk.vnuche.home.PhoneActions
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Runs on an emulator seeded with `android/scripts/seed-emulator.sh` (fake contacts in Latin, Serbian
 * Latin and Cyrillic; one missed, one incoming and one outgoing call), then
 * `./gradlew connectedDebugAndroidTest`. Checks the parts that need the real providers: matching spoken Cyrillic
 * names to the address book, "кој ме барал" from the call log, and sending an SMS.
 */
@RunWith(AndroidJUnit4::class)
class PhoneFeaturesTest {
    @get:Rule
    val permissions: GrantPermissionRule = GrantPermissionRule.grant(
        Manifest.permission.READ_CONTACTS, Manifest.permission.READ_CALL_LOG, Manifest.permission.SEND_SMS,
    )

    private val ctx = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun spokenCyrillicNamesFindLatinAndCyrillicContacts() {
        val book = PhoneContacts.load(ctx).map { it.contact }
        fun find(spoken: String) = PhoneActions.resolve(spoken, book).map { it.nickname }
        assertEquals(listOf("Gjorgji Petrovski"), find("Ѓорѓи"))
        assertEquals(listOf("Đorđe Nikolić"), find("Ѓорѓе Николиќ"))
        assertEquals(listOf("Љупчо Трајков"), find("Љупчо"))
        assertEquals(listOf("Maya Stojanovska"), find("Маја"))
    }

    @Test
    fun callBackFindsTheRightCallLogEntry() {
        assertEquals("070111001", PhoneContacts.lastCall(ctx, "missed")?.phone)
        assertEquals("070111003", PhoneContacts.lastCall(ctx, "incoming")?.phone)
        assertEquals("070999888", PhoneContacts.lastCall(ctx, "last")?.phone)
    }

    /** The app may not read SMS; check the sent box afterwards with
     *  `adb shell content query --uri content://sms/sent --projection address:body`. */
    @Test
    fun smsIsSent() {
        // Never text a real number from a real phone: emulator only (goldfish/ranchu hardware).
        assumeTrue(Build.HARDWARE in setOf("ranchu", "goldfish"))
        assertTrue(PhoneActions.sendSms(ctx, "070111004", "Тест порака од Внуче"))
    }
}
