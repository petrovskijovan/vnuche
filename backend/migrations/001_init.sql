-- Внуче app database. Run once in the SQL Editor (or `python -m scripts.migrate`).
-- It shares the Supabase project with the voice recorder, so everything lives in its own schema
-- `vnuche`, not `public`: Supabase's REST API exposes only `public`, so the recorder's browser
-- key can never reach patient data. The recorder keeps `public.speakers` / `public.recordings`.
-- The FastAPI backend connects as the postgres role (search_path vnuche) and bypasses RLS.
-- RLS is enabled everywhere with NO policies yet: browser keys can read nothing
-- until the web app (task D1) adds explicit caregiver/doctor policies.

create extension if not exists pgcrypto;
create schema if not exists vnuche;
revoke all on schema vnuche from anon, authenticated;
set search_path to vnuche, public, extensions;

-- ---------- people ----------

create table seniors (
  id uuid primary key default gen_random_uuid(),
  display_name text not null,                 -- "Цвета Петровска"
  address_as text not null,                   -- vocative used in speech: "баба Цвето"
  settings jsonb not null default '{}'::jsonb, -- tts_rate, greeting_time, missed_med_policy, inactivity_hours
  created_at timestamptz not null default now()
);

create table caregivers (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text not null,
  time_zone text not null default 'Europe/Skopje',
  created_at timestamptz not null default now()
);

create table senior_caregivers (
  senior_id uuid not null references seniors (id) on delete cascade,
  caregiver_id uuid not null references caregivers (id) on delete cascade,
  role text not null check (role in ('admin', 'member')),
  health_access boolean not null default true,
  primary key (senior_id, caregiver_id)
);

create table doctors (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text not null,                 -- "д-р Ана Петровска"
  practice text,
  created_at timestamptz not null default now()
);

create table doctor_patients (
  doctor_id uuid not null references doctors (id) on delete cascade,
  senior_id uuid not null references seniors (id) on delete cascade,
  primary key (doctor_id, senior_id)
);

create table consents (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  kind text not null check (kind in ('app_terms', 'caregiver_health_access')),
  version text not null,
  given_by text not null,                     -- who recorded it (caregiver id or "senior in person")
  given_at timestamptz not null default now()
);

-- ---------- devices and pairing ----------

create table devices (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  token_hash text not null unique,            -- sha256 of the bearer token; the token itself is never stored
  fcm_token text,
  last_seen timestamptz,
  created_at timestamptz not null default now(),
  revoked_at timestamptz
);

create table pairing_codes (
  code text primary key,                      -- 6 digits
  senior_id uuid not null references seniors (id) on delete cascade,
  created_by uuid not null references caregivers (id) on delete cascade,
  expires_at timestamptz not null,
  used_at timestamptz
);

-- ---------- phone config ----------

create table contacts (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  nickname text not null,                     -- "ќерка ми", "Марко"
  label text,                                 -- disambiguation: "синот", "соседот"
  phone text not null,                        -- E.164: +38970123456
  preferred_channel text not null default 'gsm' check (preferred_channel in ('gsm', 'viber', 'whatsapp')),
  is_emergency boolean not null default false,
  emergency_order smallint,
  photo_path text,                            -- Supabase Storage path
  created_at timestamptz not null default now()
);
create index contacts_senior_idx on contacts (senior_id);

create table medications (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  name text not null,                         -- "Амлодипин"
  dose text,                                  -- "5 mg, една таблета"
  purpose text,                               -- "за притисок" (used in speech)
  times time[] not null,                      -- {08:00,20:00}
  days smallint[],                            -- ISO weekdays 1-7; null = every day
  active boolean not null default true,
  created_at timestamptz not null default now()
);
create index medications_senior_idx on medications (senior_id);

create table med_events (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  medication_id uuid references medications (id) on delete set null,
  scheduled_at timestamptz not null,
  status text not null check (status in ('pending', 'taken', 'missed')),
  updated_at timestamptz not null default now()
);
create index med_events_senior_idx on med_events (senior_id, scheduled_at);

-- ---------- doctor-published health data ----------
-- Nothing is visible to the patient until published_at is set.

create table lab_panels (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  title text not null,                        -- "Крвна слика и биохемија"
  sampled_at date not null,
  status text not null check (status in ('ok', 'control', 'call')), -- ✅ / ⚠️ / 📞
  note text not null,                         -- plain-language note, read verbatim on grounding failure
  in_person_only boolean not null default false,
  published_at timestamptz,
  created_at timestamptz not null default now()
);
create index lab_panels_senior_idx on lab_panels (senior_id, published_at);

create table lab_values (
  id bigint generated always as identity primary key,
  panel_id uuid not null references lab_panels (id) on delete cascade,
  test_name text not null,                    -- "Глукоза"
  value numeric not null,
  unit text not null,                         -- "mmol/L"
  ref_low numeric,
  ref_high numeric,
  -- range flag computed by the database, never by the LLM
  flag text generated always as (
    case
      when ref_low is not null and value < ref_low then 'low'
      when ref_high is not null and value > ref_high then 'high'
      else 'normal'
    end
  ) stored
);
create index lab_values_panel_idx on lab_values (panel_id);

create table findings (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  kind text not null,                         -- "Ехо на срце", "Рендген на бели дробови"
  performed_at date not null,
  summary text not null,
  status text not null check (status in ('ok', 'control', 'call')),
  note text not null,
  in_person_only boolean not null default false,
  published_at timestamptz,
  created_at timestamptz not null default now()
);
create index findings_senior_idx on findings (senior_id, published_at);

create table therapy (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  drug text not null,
  dose text not null,
  schedule_text text not null,                -- "наутро по појадок"
  start_date date not null,
  end_date date,
  note text,
  published_at timestamptz,
  created_at timestamptz not null default now()
);
create index therapy_senior_idx on therapy (senior_id, published_at);

create table doctor_notes (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  text text not null,
  published_at timestamptz,
  created_at timestamptz not null default now()
);

create table callback_requests (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  reason text not null,
  created_at timestamptz not null default now(),
  handled_at timestamptz
);

-- ---------- events, audit ----------

create table events (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  device_id uuid references devices (id) on delete set null,
  kind text not null,                         -- sos, med_taken, med_missed, action, heartbeat
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index events_senior_idx on events (senior_id, created_at);

-- Encrypted (Fernet) transcript + tool calls + answer. No audio, ever.
-- Purged after AUDIT_RETENTION_DAYS by the backend scheduler.
create table audit_log (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  device_id uuid references devices (id) on delete set null,
  ciphertext text not null,
  created_at timestamptz not null default now()
);
create index audit_log_created_idx on audit_log (created_at);

create table caregiver_views (
  id bigint generated always as identity primary key,
  caregiver_id uuid not null references caregivers (id) on delete cascade,
  senior_id uuid not null references seniors (id) on delete cascade,
  resource text not null,
  viewed_at timestamptz not null default now()
);

-- ---------- RLS: deny-by-default ----------
do $$
declare t text;
begin
  foreach t in array array[
    'seniors','caregivers','senior_caregivers','doctors','doctor_patients','consents',
    'devices','pairing_codes','contacts','medications','med_events','lab_panels','lab_values',
    'findings','therapy','doctor_notes','callback_requests','events','audit_log','caregiver_views'
  ] loop
    execute format('alter table vnuche.%I enable row level security', t);
  end loop;
end $$;
