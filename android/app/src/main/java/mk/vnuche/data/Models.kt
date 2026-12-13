package mk.vnuche.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

// Mirrors backend/app/main.py requests and responses. Unknown fields are ignored.

/** What the phone should do after a turn ("call_contact", "send_sms", "emergency", ...); [args] by name. */
@Serializable
data class VoiceAction(
    val type: String,
    val args: JsonObject = JsonObject(emptyMap()),
) {
    fun arg(name: String): String? = (args[name] as? JsonPrimitive)?.contentOrNull
}

/** Answer of `POST /voice`: what was heard, what to say, and an optional [action]. */
@Serializable
data class VoiceResponse(
    val transcript: String = "",
    val say: String = "",
    val action: VoiceAction? = null,
    @SerialName("expects_reply") val expectsReply: Boolean = false,
    /** The answer came from health data: kept out of the history while the phone is locked. */
    val health: Boolean = false,
)

/** One earlier message of the current chat, sent with each turn so the assistant remembers it. */
@Serializable
data class HistoryItem(val role: String, val text: String, val health: Boolean = false)

/** A family contact from the caregiver, or (with [fromPhone]) one from the phone's address book. */
@Serializable
data class Contact(
    val nickname: String,
    val label: String? = null,
    val phone: String,
    @SerialName("preferred_channel") val preferredChannel: String = "gsm",
    @SerialName("is_emergency") val isEmergency: Boolean = false,
    @SerialName("emergency_order") val emergencyOrder: Int? = null,
    @SerialName("photo_path") val photoPath: String? = null,
    /** From the phone's address book (PhoneContacts), not from the caregiver; never sent anywhere. */
    @Transient val fromPhone: Boolean = false,
) {
    /** Shown under the photo tile and used in yes/no questions: "Марко (синот)". */
    val displayName: String get() = if (label.isNullOrBlank()) nickname else "$nickname ($label)"
}

/** One medicine from the doctor's therapy; [ApiClient.deviceConfig] drops entries without a name. */
@Serializable
data class Medication(
    val name: String = "",
    val dose: String? = null,
    val purpose: String? = null,
    val times: List<String> = emptyList(), // "08:00"
    val days: List<Int>? = null,           // ISO weekdays 1-7, null = every day
)

/** The senior: [addressAs] is the vocative used in speech ("баба Вера"); [settings] holds e.g. `tts_rate`. */
@Serializable
data class SeniorInfo(
    @SerialName("display_name") val displayName: String,
    @SerialName("address_as") val addressAs: String,
    val settings: JsonObject = JsonObject(emptyMap()),
)

/** Answer of `GET /device/config`. */
@Serializable
data class DeviceConfig(
    val senior: SeniorInfo,
    val contacts: List<Contact> = emptyList(),
    val medications: List<Medication> = emptyList(),
    @SerialName("doctor_updates") val doctorUpdates: List<DoctorUpdate> = emptyList(),
    /** Fixed sentences of spoken vitals alerts ("Седнете и одморете."), cached ahead of time. */
    @SerialName("alert_phrases") val alertPhrases: List<String> = emptyList(),
)

/** Something the doctor published lately: id and [kind] (lab, finding, note, document), no content. */
@Serializable
data class DoctorUpdate(val id: String = "", val kind: String = "")

/** Body of `POST /pair`. */
@Serializable
data class PairRequest(val code: String, @SerialName("fcm_token") val fcmToken: String? = null)

/** Answer of `POST /pair`: the device token is stored encrypted by [SecurePrefs]. */
@Serializable
data class PairResponse(
    @SerialName("device_token") val deviceToken: String,
    @SerialName("device_id") val deviceId: String,
    @SerialName("senior_id") val seniorId: String,
)

/** Body of `POST /tts`. */
@Serializable
data class TtsRequest(val text: String)

/** One dose taken on any phone of this senior or by voice; [scheduled] is "2026-12-12T08:00". */
@Serializable
data class TakenDose(val medication: String, val scheduled: String)

/** Answer of `GET /device/doses`: doses taken in the last 3 days. */
@Serializable
data class TakenDoses(val taken: List<TakenDose> = emptyList())

/** Body of `POST /device/doses` ("Го зедов"). [reportId] is one per press: a retry sends the same one. */
@Serializable
data class DoseReport(
    val medication: String,
    val dose: String? = null,
    val scheduled: String? = null,
    @SerialName("report_id") val reportId: String? = null,
)

/** Answer of `POST /device/doses`: [doubleDose] when this dose was already reported (another phone or by voice). */
@Serializable
data class DoseReportResult(
    val duplicate: Boolean = false,
    @SerialName("double_dose") val doubleDose: Boolean = false,
    val warning: String? = null,
)

/**
 * A vitals alert to speak ("Вера, притисокот ви е 186 на 112. …"). [say] is [text] split into
 * sentences: the first carries the values, the rest are fixed and already cached.
 */
@Serializable
data class VitalsAlert(
    val id: Long,
    @SerialName("class") val kind: String = "",
    val ts: Long = 0,
    val say: List<String> = emptyList(),
    val text: String = "",
    /** The measured values, e.g. {"sys": 186, "dia": 112} for hypertension. */
    val values: Map<String, Double?> = emptyMap(),
)

/** Answer of `GET /device/alerts`: [latestId] is the newest alert id of any age (to seed a new phone). */
@Serializable
data class VitalsAlerts(
    @SerialName("latest_id") val latestId: Long = 0,
    val alerts: List<VitalsAlert> = emptyList(),
)
