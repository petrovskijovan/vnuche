// Fill in from Supabase: Project Settings -> API.
// The publishable (anon) key is safe in the browser: row-level security in
// schema.sql lets it insert rows and upload audio, never read anything back.
// Leave both empty to run in demo mode (nothing is saved).
window.RECORDER_CONFIG = {
  supabaseUrl: '',
  supabaseKey: '',
};
