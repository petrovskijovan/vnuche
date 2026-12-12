-- Vital-sign sensors (sensor-plan.md). Safe to re-run.
-- Run: .venv/Scripts/python -m scripts.migrate 002_vitals.sql
set search_path to vnuche, public, extensions;

-- One row per reading. kind: hr (bpm), steps (per 5 min), sleep (0/1), spo2 (%), sys / dia (mmHg).
create table if not exists vitals_readings (
  senior_id uuid not null references seniors (id) on delete cascade,
  ts timestamptz not null,
  kind text not null check (kind in ('hr', 'steps', 'sleep', 'spo2', 'sys', 'dia')),
  value real not null,
  source text not null default 'simulator',   -- simulator | health_connect | cuff
  primary key (senior_id, kind, ts)
);
create index if not exists vitals_readings_ts_idx on vitals_readings (senior_id, ts);

-- Alerts raised by the rule layer and/or the model (app/vitals/detector.py).
create table if not exists vitals_alerts (
  id bigint generated always as identity primary key,
  senior_id uuid not null references seniors (id) on delete cascade,
  ts timestamptz not null,                    -- time of the data that raised it
  class text not null check (class in ('hypertension', 'hypotension', 'tachycardia', 'bradycardia',
                                       'desaturation', 'inactivity', 'bp_drift')),
  score real,                                 -- model probability; 1 for a rule alone
  rule_or_model text not null check (rule_or_model in ('rule', 'model', 'rule+model')),
  detail jsonb not null default '{}'::jsonb,  -- values shown to the caregiver, e.g. {"sys":185,"dia":112}
  status text not null default 'new' check (status in ('new', 'seen')),
  created_at timestamptz not null default now()
);
create index if not exists vitals_alerts_senior_idx on vitals_alerts (senior_id, class, ts);

alter table vitals_readings enable row level security;
alter table vitals_alerts enable row level security;
