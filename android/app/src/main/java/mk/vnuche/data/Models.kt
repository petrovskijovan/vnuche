package mk.vnuche.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Mirrors backend/app/main.py responses. Unknown fields are ignored. */

@Serializable
data class VoiceAction(
    val type: String,
    val args: JsonObject = JsonObject(emptyMap()),
) {
    fun arg(name: String): String? = (args[name] as? JsonPrimitive)?.contentOrNull
}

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

@Serializable
data class Medication(
    val name: String,
    val dose: String? = null,
    val purpose: String? = null,
    val times: List<String> = emptyList(), // "08:00"
    val days: List<Int>? = null,           // ISO weekdays 1-7, null = every day
)

@Serializable
data class SeniorInfo(
    @SerialName("display_name") val displayName: String,
    @SerialName("address_as") val addressAs: String,
    val settings: JsonObject = JsonObject(emptyMap()),
)

@Serializable
data class DeviceConfig(
    val senior: SeniorInfo,
    val contacts: List<Contact> = emptyList(),
    val medications: List<Medication> = emptyList(),
)

@Serializable
data class PairRequest(val code: String, @SerialName("fcm_token") val fcmToken: String? = null)

@Serializable
data class PairResponse(
    @SerialName("device_token") val deviceToken: String,
    @SerialName("device_id") val deviceId: String,
    @SerialName("senior_id") val seniorId: String,
)

@Serializable
data class TtsRequest(val text: String)

@Serializable
data class DoseReport(val medication: String, val dose: String? = null, val scheduled: String? = null)
