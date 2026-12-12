# Внуче Android launcher

Kotlin + Jetpack Compose. Package `mk.vnuche`, minSdk 29 (Android 10), targetSdk 36, compileSdk 37.1.

Toolchain: Gradle 9.9.4, AGP 9.5.3 (built-in Kotlin, so there is no `kotlin-android` plugin), Kotlin 2.5.0, Compose BOM 2026.12.00.
To build from the command line, use Android Studio's bundled JDK:
```
export JAVA_HOME="/c/Program Files/Android/Android Studio/jbr"
./gradlew assembleDebug
```

## Open and run

1. Install Android Studio. Open this `android/` folder and let Gradle sync.
2. Start the backend in demo mode, with no `DATABASE_URL`:
   ```
   cd backend
   .venv/Scripts/uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
3. Run on an emulator. Debug builds call `http://10.0.2.2:8000` and use the demo token for "баба Вера", so pairing is skipped.
4. To run on a physical phone on the same Wi-Fi, build with the laptop's IP:
   ```
   ./gradlew installDebug -PvnucheApiUrl=http://192.168.1.20:8000
   ```
5. On the phone, press Home and choose **Внуче** as the default home app.

Debug builds **never dial 194**: `EMERGENCY_NUMBER` is empty, and the app says "Тест режим" instead.

Speech comes only from OmniVoice through the backend's `/tts` (no on-device TTS). Phrases are cached on the phone; an uncached phrase that the server does not deliver in time is not spoken, and the screen still shows the text.

## Structure

| File | Task | What it does |
|---|---|---|
| `MainActivity.kt` | B2 | Home activity (HOME intent, shown over the lock screen, Back disabled) |
| `home/HomeScreen.kt` | B2 | Clock, date, greeting, next medicine, contact tiles, mic button, ПОМОШ, countdown overlay |
| `home/HomeViewModel.kt` | B9, B12, B16 | Voice turn state machine, yes/no follow-up questions, call countdown, SOS countdown |
| `home/PhoneActions.kt` | B13 | GSM call; matching what was said to a nickname |
| `pairing/PairingScreen.kt` | B4 | 6-digit pairing code |
| `voice/VoiceRecorder.kt` | B8 | 16 kHz WAV in memory; stops on tap, 2 s silence or 15 s |
| `voice/Speaker.kt` | B11 | OmniVoice WAV from `/tts`, cached on disk, interruptible, speed adjustable |
| `voice/FastPath.kt` | B10 | Local да / не / стоп / повтори / побавно |
| `data/ApiClient.kt` | B9 | `/voice`, `/tts`, `/device/config`, `/device/doses`, `/pair` |
| `data/SecurePrefs.kt` | B4 | Device token encrypted with an Android Keystore key |

`TODO(Bxx)` comments mark the next task for each spot.
