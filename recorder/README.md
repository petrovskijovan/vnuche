# Внуче voice recorder

A small web app for recording seniors saying Macedonian phone commands, health phrases and free answers. The recordings are used to fine-tune and test Whisper for Внуче + Здравје на глас.

A helper (grandchild) holds the phone. The senior sees one large phrase per screen and taps one big button. A session takes about 10 minutes and has 51 prompts:
- 20 phone commands
- 25 health phrases
- 6 free-speech questions

Read-aloud prompts appear in a different random order for each speaker. The free-speech questions come last and tell the speaker not to say names or addresses.

## Setup (about 10 minutes)

1. Create a free project at supabase.com. Choose an **EU region** (for example Frankfurt), because voice is personal data under GDPR.
2. Open **SQL Editor**, paste `schema.sql`, and run it. This creates the tables, a private `audio` bucket and insert-only policies.
3. Open **Project Settings → API**. Copy `config.example.js` to `config.js` (it is gitignored), then paste the project URL and the publishable (anon) key into it.
4. Deploy this folder as a static site, for example on Netlify Drop, Cloudflare Pages or GitHub Pages. The microphone needs **HTTPS**.

To test locally, run `python -m http.server 8000` in this folder and open http://localhost:8000. Browsers treat `localhost` as secure, so the microphone works there. If `config.js` is empty, the app runs in demo mode and saves nothing.

## Security model

- The browser key can only **insert** rows and upload audio. It cannot list, play back or delete any recording.
- The bucket is private and accepts only audio files of 5 MB or less.
- Only the service-role key (used by `export.py`) can read the data. Never put that key in `config.js`.

## Recording protocol for helpers

- Use a quiet room. Turn off the TV and radio. Hold the phone 20–30 cm from the senior's mouth.
- Read the consent screen aloud, then tick the box only if the senior agrees.
- If the senior can't read the phrase, read it aloud yourself and let them repeat it.
- If they say something different, open "Учесникот кажа нешто поинаку?" and type exactly what they said. The transcript must match the audio.
- Stop whenever the senior is tired by tapping "Заврши тука". Unfinished sessions can be resumed on the same phone.
- Write down the speaker code from the last screen and give it to the senior. They need it to have their recordings deleted.

## Exporting for training

```powershell
pip install requests   # ffmpeg must also be on PATH
$env:SUPABASE_URL = "https://xxxx.supabase.co"
$env:SUPABASE_SERVICE_KEY = "..."
python export.py export
```

This writes `export/audio/*.wav` (16 kHz mono) and `export/metadata.csv`, which loads directly as a Hugging Face `audiofolder` dataset. It is safe to re-run after a failure: each clip is written as `.part.wav` and then renamed. Free-speech clips without a transcript go to `export/untranscribed.tsv`.

Split train and test **by speaker, not by clip**. The 20-senior held-out test set must never appear in training.
