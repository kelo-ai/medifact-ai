CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    last_login TEXT
);
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY,
    user_id INTEGER UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date_of_birth TEXT, gender TEXT, blood_group TEXT, phone TEXT, city TEXT,
    emergency_contact_name TEXT, emergency_contact_phone TEXT,
    allergies_enc TEXT, chronic_conditions_enc TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'en',
    slot_morning TEXT NOT NULL DEFAULT '08:00',
    slot_afternoon TEXT NOT NULL DEFAULT '14:00',
    slot_evening TEXT NOT NULL DEFAULT '18:00',
    slot_night TEXT NOT NULL DEFAULT '22:00',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL, original_filename TEXT, stored_path TEXT NOT NULL,
    sha256 TEXT NOT NULL, mime_type TEXT NOT NULL,
    uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT NOT NULL DEFAULT 'pending_verification'
        CHECK (status IN ('pending_verification','verified','rejected')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id, sha256);
CREATE TABLE IF NOT EXISTS prescriptions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
    doctor_name TEXT, clinic TEXT, prescription_date TEXT,
    diagnosis_as_written_enc TEXT, raw_ocr_text_enc TEXT, extraction_json_enc TEXT,
    verified_at TEXT, extraction_method TEXT, ocr_confidence REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS medicines (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    prescription_id INTEGER REFERENCES prescriptions(id) ON DELETE CASCADE,
    name TEXT NOT NULL, strength TEXT, form TEXT, dose TEXT,
    frequency_raw TEXT, frequency_parsed TEXT, timing TEXT,
    duration_raw TEXT, duration_days INTEGER, instructions TEXT,
    needs_clarification INTEGER NOT NULL DEFAULT 0, clarification_reason TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS medication_schedules (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    slot TEXT NOT NULL, time_of_day TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS dose_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    schedule_id INTEGER REFERENCES medication_schedules(id) ON DELETE CASCADE,
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','taken','missed','skipped')),
    actioned_at TEXT, note TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (schedule_id, scheduled_at)
);
CREATE INDEX IF NOT EXISTS idx_dose_user_time ON dose_events(user_id, scheduled_at);
CREATE TABLE IF NOT EXISTS lab_reports (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
    lab_name TEXT, sample_date TEXT, verified_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS lab_results (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lab_report_id INTEGER NOT NULL REFERENCES lab_reports(id) ON DELETE CASCADE,
    test_name TEXT NOT NULL, value_text TEXT, value_num REAL, unit TEXT,
    reference_range_text TEXT, range_low REAL, range_high REAL, flag_as_printed TEXT,
    status TEXT NOT NULL DEFAULT 'range_not_provided',
    explanation_en TEXT, explanation_ur TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS timeline_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_date TEXT NOT NULL, event_type TEXT NOT NULL, title TEXT NOT NULL, summary TEXT,
    ref_table TEXT, ref_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS record_chunks (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ref_table TEXT NOT NULL, ref_id INTEGER NOT NULL, citation_id TEXT NOT NULL, text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS assistant_messages (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL, content TEXT NOT NULL, citations_json TEXT, safety_status TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS safety_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    source TEXT NOT NULL, status TEXT NOT NULL, reasons_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY,
    prompt_name TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER,
    latency_ms INTEGER, status TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    action TEXT NOT NULL, target TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
