package mk.vnuche.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : IOException("HTTP $code: $message")

/**
 * Backend client. All calls are blocking OkHttp calls moved to Dispatchers.IO.
 * [tokenProvider] returns the device token from pairing (null = not paired).
 */
class ApiClient(
    private val baseUrl: String,
    private val tokenProvider: () -> String?,
) {
    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false }

    private val http = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        // ASR + LLM; the voice turn budget is ~3 s, but CPU ASR during development is slower.
        .callTimeout(15, TimeUnit.SECONDS)
        .build()

    private fun authed(builder: Request.Builder): Request.Builder {
        val token = tokenProvider() ?: throw ApiException(401, "device not paired")
        return builder.header("Authorization", "Bearer $token")
    }

    private fun execute(request: Request): String =
        http.newCall(request).execute().use { r ->
            val body = r.body.string()
            if (!r.isSuccessful) throw ApiException(r.code, body.take(200))
            body
        }

    /** One voice turn. Send [wav] (16 kHz mono PCM16 WAV) or, for testing, [text]. */
    /**
     * [phoneContacts]: display names of the address-book tiles shown on screen ("Често"), so ASR and
     * the LLM know them. Names only, never numbers; the backend uses them for this turn and stores nothing.
     * [history]: the current chat, oldest first, so "јави му се" knows who; also used for this turn only.
     */
    suspend fun voice(
        wav: ByteArray?,
        text: String?,
        deviceUnlocked: Boolean,
        phoneContacts: List<String> = emptyList(),
        history: List<HistoryItem> = emptyList(),
    ): VoiceResponse =
        withContext(Dispatchers.IO) {
            val context = buildJsonObject {
                put("device_unlocked", deviceUnlocked)
                putJsonArray("phone_contacts") { phoneContacts.forEach { add(it) } }
                put("history", json.encodeToJsonElement(history))
            }
            val form = MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("context", context.toString())
            if (wav != null) {
                form.addFormDataPart("audio", "turn.wav", wav.toRequestBody("audio/wav".toMediaType()))
            } else {
                form.addFormDataPart("text", text.orEmpty())
            }
            val req = authed(Request.Builder().url("$baseUrl/voice").post(form.build())).build()
            json.decodeFromString<VoiceResponse>(execute(req))
        }

    /** Macedonian speech (OmniVoice via the VEZILKA gateway) as WAV bytes. */
    suspend fun tts(text: String): ByteArray = withContext(Dispatchers.IO) {
        val body = json.encodeToString(TtsRequest(text)).toRequestBody("application/json".toMediaType())
        val req = authed(Request.Builder().url("$baseUrl/tts").post(body)).build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw ApiException(r.code, "tts failed")
            r.body.bytes()
        }
    }

    suspend fun deviceConfig(): DeviceConfig = withContext(Dispatchers.IO) {
        val req = authed(Request.Builder().url("$baseUrl/device/config").get()).build()
        json.decodeFromString<DeviceConfig>(execute(req))
    }

    /** "Го зедов": the caregiver page shows the medicine. [scheduled] is the local dose time, ISO. */
    suspend fun reportDose(medication: String, dose: String?, scheduled: String?): Unit = withContext(Dispatchers.IO) {
        val body = json.encodeToString(DoseReport(medication, dose, scheduled)).toRequestBody("application/json".toMediaType())
        execute(authed(Request.Builder().url("$baseUrl/device/doses").post(body)).build())
    }

    suspend fun pair(code: String, fcmToken: String? = null): PairResponse = withContext(Dispatchers.IO) {
        val body = json.encodeToString(PairRequest(code, fcmToken)).toRequestBody("application/json".toMediaType())
        val req = Request.Builder().url("$baseUrl/pair").post(body).build()
        json.decodeFromString<PairResponse>(execute(req))
    }
}
