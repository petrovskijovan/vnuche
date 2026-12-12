# Doctor panel (D2): simple version

Status: built as `/doctor` (`app/doctor.py`); written 2026-12-12 as a draft, **demo mode** (no consent, RLS or view logging; demo data only). Replaces nothing in `launcher-decisions.md`; it narrows task D2 in
`launcher-tasks.md`. Items marked **[CONFIRM]** are defaults chosen to keep it simple; change them if needed.

## Goal

One page per patient where the doctor either fills in a form or uploads a PDF (or both), then
publishes. Published results are visible to the patient (by voice) and to the patient's caregivers
(in the caregiver portal).

## Screens

1. **Login**: Supabase magic link, role `doctor` (D1). As built: `DOCTOR_PASSWORD` or `DOCTOR_AUTO_LOGIN=1`, no magic links.
2. **Patient list**: only the doctor's own patients (`doctor_patients`).
3. **Patient page = input page**, two parts side by side:

   **A. Form** (one tab per type, maps 1:1 to existing tables)
   | Tab | Fields | Table |
   |---|---|---|
   | Лабораторија | title, sample date, rows: test, value, unit, ref_low, ref_high | `lab_panels` + `lab_values` (flag computed by DB) |
   | Наод | type, date, summary | `findings` |
   | Терапија | drug, dose, schedule, start, end | `therapy` |
   | Белешка | free text | `doctor_notes` |

   Every lab result / finding also has: status ✅ Уредно / ⚠️ Потребна контрола / 📞 Јавете се,
   a plain-language note, and an "само лично" checkbox.

   **B. Upload space**
   - Drag-and-drop or "Прикачи PDF". PDF only, max 10 MB.
   - The file is attached to the result being entered (or to the patient, if no result is open).
   - Shows the list of uploaded files with date and a "Отвори" link.

4. **"Објави на пациентот"** button: sets `published_at` on the record and its attachments, sends the
   push "Имате нови резултати од лекарот" (no values).

## Who sees what

| | Before publish | After publish |
|---|---|---|
| Doctor | form data + PDFs | form data + PDFs |
| Patient (phone, voice) | nothing | form data only; the PDF is never read aloud |
| Caregivers | nothing | form data + PDFs, read-only |

- **Demo mode:** no consent check and no view logging. Caregivers simply see everything the
  doctor has published for their senior.
- The phone reads only the form fields, because the grounding check (C6) needs structured values.
  **[CONFIRM]** A PDF uploaded without a filled form is therefore visible to caregivers but the
  patient only hears "наодот е готов".
- **[CONFIRM]** `in_person_only` hides the values from the patient only; caregivers still see them.

## Data changes

New table plus a private Supabase Storage bucket `documents`:

```sql
create table documents (
  id uuid primary key default gen_random_uuid(),
  senior_id uuid not null references seniors (id) on delete cascade,
  doctor_id uuid not null references doctors (id),
  lab_panel_id uuid references lab_panels (id) on delete set null,
  finding_id uuid references findings (id) on delete set null,
  storage_path text not null,           -- documents/<senior_id>/<id>.pdf
  file_name text not null,
  published_at timestamptz,
  created_at timestamptz not null default now()
);
```

Demo mode: no RLS policies, no consent check. The panel filters by `doctor_patients` /
`senior_caregivers` in its queries only. The Storage bucket is private; files are opened through
signed URLs.

## Caregiver portal (D3) addition

"Резултати" tab: list of published results with status, note, values and the attached PDFs.
No view logging in demo mode.

## Out of scope for now

- Automatic extraction of values from the PDF into the form. **[CONFIRM]** Doctor types the values.
- Editing or deleting after publish (only before publish).

## Tasks

- D2a: patient page with the 4 form tabs + publish (HLT) · P0
- D2b: upload space, `documents` table, Storage bucket (HLT) · P0
- D3a: caregiver "Резултати" tab with PDFs (EVP) · P1
