-- Doctor panel (doctor-panel.md, task D2), demo mode. Runs after 001 (002 is vitals). Safe to re-run.
-- Run: .venv/Scripts/python -m scripts.migrate 003_doctor_panel.sql
set search_path to vnuche, public, extensions;

-- PDFs attached by the doctor. Demo: the file is kept in the row (max 10 MB, checked by the API)
-- instead of a Supabase Storage bucket, so no service-role key is needed. The phone never reads
-- them; the doctor opens all of them, the caregiver page only published ones.
create table if not exists documents (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  lab_panel_id uuid references lab_panels (id) on delete set null,
  finding_id uuid references findings (id) on delete set null,
  file_name text not null,
  content_type text not null default 'application/pdf',
  size_bytes integer not null,
  content bytea not null,
  published_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists documents_senior_idx on documents (senior_id, created_at);
alter table documents enable row level security;

-- One doctor action ("add medicine") writes both the therapy the assistant reads aloud and the
-- phone's reminder; this link lets "remove medicine" stop both.
alter table therapy add column if not exists medication_id uuid references medications (id) on delete set null;
