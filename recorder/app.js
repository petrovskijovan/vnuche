'use strict';

const CONSENT_VERSION = 'v1-2026-12-09';
const STORE_KEY = 'vnuche-recorder-session';
const MAX_MS = { command: 10000, medical: 10000, free: 30000 };
const MIN_MS = 500;
const EXT = { 'audio/webm': 'webm', 'audio/mp4': 'm4a', 'audio/ogg': 'ogg' };

const cfg = window.RECORDER_CONFIG || {};
const db = cfg.supabaseUrl && cfg.supabaseKey && window.supabase
  ? window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseKey, { auth: { persistSession: false } })
  : null;

const promptById = Object.fromEntries(window.PROMPTS.map((p) => [p.id, p]));
const $ = (id) => document.getElementById(id);

// session: { speakerId, ageBracket, gender, order: [promptId], index, saved, speakerSaved }
let session = null;
let stream = null;
let recorder = null;
let chunks = [];
let recStart = 0;
let autoStopTimer = null;
let tickTimer = null;
let take = null; // { blob, type, durationMs, path, uploaded }
let busy = false;
const draft = {};

function show(name) {
  document.querySelectorAll('section[data-screen]').forEach((s) => {
    s.hidden = s.dataset.screen !== name;
  });
  window.scrollTo(0, 0);
}

function setStatus(el, text, isError = false) {
  el.textContent = text;
  el.classList.toggle('error', isError);
}

function saveSession() { localStorage.setItem(STORE_KEY, JSON.stringify(session)); }
function loadSession() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY)); } catch { return null; }
}

function shuffle(a) {
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

// Read-aloud prompts in random order per speaker (avoids order effects),
// free-speech questions last, once the speaker is warmed up.
function buildOrder() {
  const fixed = window.PROMPTS.filter((p) => p.category !== 'free').map((p) => p.id);
  const free = window.PROMPTS.filter((p) => p.category === 'free').map((p) => p.id);
  return [...shuffle(fixed), ...free];
}

function currentPrompt() { return promptById[session.order[session.index]]; }

// ---------- consent ----------

function initConsent() {
  $('consent-check').addEventListener('change', (e) => { $('consent-next').disabled = !e.target.checked; });
  $('consent-next').addEventListener('click', () => show('speaker'));

  const prev = loadSession();
  // A saved session whose prompts no longer exist (prompts.js changed) is not offered.
  if (prev && Array.isArray(prev.order) && prev.index < prev.order.length
      && prev.order.every((id) => promptById[id])) {
    $('resume-info').textContent = `${prev.index} / ${prev.order.length}`;
    $('resume-box').hidden = false;
    $('resume-btn').addEventListener('click', async () => {
      session = prev;
      show('record');
      renderPrompt();
    });
  }
}

// ---------- speaker ----------

function initSpeaker() {
  document.querySelectorAll('.choices').forEach((group) => {
    group.addEventListener('click', (e) => {
      const btn = e.target.closest('button');
      if (!btn) return;
      group.querySelectorAll('button').forEach((b) => b.classList.toggle('selected', b === btn));
      draft[group.dataset.field] = btn.dataset.value;
      $('speaker-start').disabled = !(draft.ageBracket && draft.gender);
    });
  });

  $('speaker-start').addEventListener('click', async () => {
    session = {
      speakerId: crypto.randomUUID(),
      ageBracket: draft.ageBracket,
      gender: draft.gender,
      order: buildOrder(),
      index: 0,
      saved: 0,
      speakerSaved: false,
    };
    $('speaker-start').disabled = true;
    const ok = await ensureSpeaker($('speaker-status'));
    $('speaker-start').disabled = false;
    if (!ok) return;
    saveSession();
    show('record');
    renderPrompt();
  });
}

async function ensureSpeaker(statusEl) {
  if (session.speakerSaved || !db) { session.speakerSaved = true; return true; }
  setStatus(statusEl, 'Се зачувува…');
  const { error } = await db.from('speakers').insert({
    id: session.speakerId,
    age_bracket: session.ageBracket,
    gender: session.gender,
    consent_version: CONSENT_VERSION,
  });
  if (error) {
    console.error(error);
    setStatus(statusEl, 'Не успеа зачувувањето. Проверете интернет и обидете се пак.', true);
    return false;
  }
  session.speakerSaved = true;
  saveSession();
  setStatus(statusEl, '');
  return true;
}

// ---------- recording ----------

function renderPrompt() {
  if (session.index >= session.order.length) { finish(); return; }
  const p = currentPrompt();
  const total = session.order.length;
  $('progress-text').textContent = `${session.index + 1} / ${total}`;
  $('progress-bar').style.width = `${(100 * session.index) / total}%`;
  $('prompt-category').textContent = window.CATEGORY_LABELS[p.category];
  $('prompt-text').textContent = p.text;
  if (p.category === 'free') {
    $('prompt-hint').textContent = 'Одговорете со свои зборови, до 30 секунди. Не кажувајте имиња ни адреси.';
    $('transcript-summary').textContent = 'Запишете што кажа (не е задолжително)';
  } else {
    $('prompt-hint').textContent = 'Кажете ја реченицата природно, како секој ден. Ако учесникот не чита, помошникот ја чита гласно.';
    $('transcript-summary').textContent = 'Учесникот кажа нешто поинаку?';
  }
  resetTake();
}

function resetTake() {
  if (take && take.url) URL.revokeObjectURL(take.url);
  take = null;
  $('transcript').value = '';
  $('transcript-box').open = false;
  $('review').hidden = true;
  $('rec-btn').hidden = false;
  $('rec-btn').classList.remove('recording');
  $('rec-label').textContent = 'Снимај';
  $('rec-timer').textContent = '';
  setStatus($('status'), '');
}

function pickMime() {
  const types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
  return types.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || '';
}

async function startRec() {
  if (!window.MediaRecorder) {
    setStatus($('status'), 'Овој прелистувач не може да снима. Користете Chrome.', true);
    return;
  }
  try {
    if (!stream) stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
  } catch (e) {
    console.error(e);
    setStatus($('status'), 'Нема пристап до микрофонот. Дозволете го во прелистувачот.', true);
    return;
  }
  const mime = pickMime();
  recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  chunks = [];
  recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  recorder.onstop = onRecStop;
  recorder.start();
  recStart = performance.now();

  const limit = MAX_MS[currentPrompt().category];
  autoStopTimer = setTimeout(stopRec, limit);
  tickTimer = setInterval(() => {
    const s = Math.floor((performance.now() - recStart) / 1000);
    $('rec-timer').textContent = `${s} / ${limit / 1000} сек.`;
  }, 250);
  $('rec-btn').classList.add('recording');
  $('rec-label').textContent = 'Стоп';
  setStatus($('status'), '');
}

function stopRec() {
  clearTimeout(autoStopTimer);
  clearInterval(tickTimer);
  if (recorder && recorder.state === 'recording') recorder.stop();
}

// Stop and throw the take away (skip, end): onstop fires later, when the next prompt is already
// shown, and would otherwise file this audio under the next prompt's id.
function cancelRec() {
  if (recorder) recorder.onstop = null;
  stopRec();
}

function onRecStop() {
  const durationMs = Math.round(performance.now() - recStart);
  const type = (recorder.mimeType || 'audio/webm').split(';')[0];
  const blob = new Blob(chunks, { type });
  $('rec-btn').classList.remove('recording');
  $('rec-label').textContent = 'Снимај';
  $('rec-timer').textContent = '';
  if (durationMs < MIN_MS || blob.size === 0) {
    setStatus($('status'), 'Снимката е прекратка. Обидете се пак.', true);
    return;
  }
  const p = currentPrompt();
  take = {
    blob,
    type,
    durationMs,
    url: URL.createObjectURL(blob),
    path: `${session.speakerId}/${p.id}-${Date.now()}.${EXT[type] || 'bin'}`,
    uploaded: false,
  };
  $('playback').src = take.url;
  $('rec-btn').hidden = true;
  $('review').hidden = false;
}

async function saveTake() {
  if (!take || busy) return;
  const p = currentPrompt();
  const typed = $('transcript').value.trim();
  // Read-aloud prompts default to the prompt text; free speech stays null until transcribed.
  const transcript = typed || (p.category === 'free' ? null : p.text);

  setBusy(true);
  setStatus($('status'), 'Се зачувува…');
  try {
    if (db) {
      if (!(await ensureSpeaker($('status')))) throw new Error('speaker insert failed');
      if (!take.uploaded) {
        const up = await db.storage.from('audio').upload(take.path, take.blob, { contentType: take.type, upsert: false });
        if (up.error) throw up.error;
        take.uploaded = true;
      }
      const ins = await db.from('recordings').insert({
        speaker_id: session.speakerId,
        prompt_id: p.id,
        category: p.category,
        prompt_text: p.text,
        transcript,
        audio_path: take.path,
        mime_type: take.type,
        duration_ms: take.durationMs,
      });
      if (ins.error) throw ins.error;
    }
    session.index += 1;
    session.saved += 1;
    saveSession();
    renderPrompt();
  } catch (e) {
    console.error(e);
    setStatus($('status'), 'Не успеа зачувувањето. Проверете интернет и притиснете „Зачувај“ пак.', true);
  } finally {
    setBusy(false);
  }
}

function setBusy(on) {
  busy = on;
  ['save-btn', 'redo-btn', 'skip-btn', 'end-btn'].forEach((id) => { $(id).disabled = on; });
}

function skip() {
  if (busy) return;
  cancelRec();
  session.index += 1;
  saveSession();
  renderPrompt();
}

// Uses a Macedonian browser voice if the device has one; otherwise the helper reads aloud.
function mkVoice() {
  if (!window.speechSynthesis) return null;
  return speechSynthesis.getVoices().find((v) => v.lang && v.lang.toLowerCase().startsWith('mk')) || null;
}

function initSpeak() {
  const update = () => { $('speak-btn').hidden = !mkVoice(); };
  update();
  if (window.speechSynthesis) speechSynthesis.addEventListener('voiceschanged', update);
  $('speak-btn').addEventListener('click', () => {
    const v = mkVoice();
    if (!v) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(currentPrompt().text);
    u.voice = v;
    u.lang = v.lang;
    u.rate = 0.85;
    speechSynthesis.speak(u);
  });
}

function initRecord() {
  $('rec-btn').addEventListener('click', () => {
    if (recorder && recorder.state === 'recording') stopRec();
    else startRec();
  });
  $('redo-btn').addEventListener('click', resetTake);
  $('save-btn').addEventListener('click', saveTake);
  $('skip-btn').addEventListener('click', skip);
  $('end-btn').addEventListener('click', () => { if (!busy) { cancelRec(); finish(); } });
}

// ---------- done ----------

function finish() {
  if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
  $('done-count').textContent = String(session.saved);
  $('done-code').textContent = session.speakerId.slice(0, 8).toUpperCase();
  localStorage.removeItem(STORE_KEY);
  show('done');
}

function initDone() {
  $('new-btn').addEventListener('click', () => location.reload());
}

// ---------- boot ----------

if (!db) $('demo-banner').hidden = false;
initConsent();
initSpeaker();
initRecord();
initSpeak();
initDone();
show('consent');
