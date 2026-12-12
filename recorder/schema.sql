-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- The browser (anon/publishable key) may only INSERT. It can never read,
-- change or delete rows or audio. Export uses the service-role key (export.py).

create table public.speakers (
  id uuid primary key,
  age_bracket text not null check (age_bracket in ('under-60', '60-69', '70-79', '80+')),
  gender text not null check (gender in ('female', 'male')),
  consent_version text not null,
  created_at timestamptz not null default now()
);

create table public.recordings (
  id bigint generated always as identity primary key,
  speaker_id uuid not null references public.speakers (id) on delete cascade,
  prompt_id text not null,
  category text not null check (category in ('command', 'medical', 'free')),
  prompt_text text not null,
  transcript text, -- null for free speech until someone transcribes it
  audio_path text not null unique,
  mime_type text not null,
  duration_ms integer not null check (duration_ms between 1 and 60000),
  created_at timestamptz not null default now()
);

create index recordings_speaker_idx on public.recordings (speaker_id);

alter table public.speakers enable row level security;
alter table public.recordings enable row level security;

create policy "anon can insert speakers" on public.speakers
  for insert to anon with check (true);
create policy "anon can insert recordings" on public.recordings
  for insert to anon with check (true);
-- No select/update/delete policies: anon cannot read anything back.

-- Private bucket, 5 MB per file, audio only.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('audio', 'audio', false, 5242880, array['audio/webm', 'audio/mp4', 'audio/ogg']);

create policy "anon can upload audio" on storage.objects
  for insert to anon with check (bucket_id = 'audio');

-- Deleting a speaker on request (code = first 8 chars of the id, shown on the done screen):
--   select id from public.speakers where id::text ilike 'abcd1234%';
--   delete from public.speakers where id = '<full id>';   -- cascades to recordings rows
-- Then delete the folder '<full id>/' in Storage -> audio.
