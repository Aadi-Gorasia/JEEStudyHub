CREATE TABLE IF NOT EXISTS questions (
 id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, subject TEXT NOT NULL,
 chapter TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
 source TEXT NOT NULL, answer TEXT, seconds INTEGER NOT NULL,
 ready INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS q_lookup ON questions(subject,chapter,kind,ready);
CREATE INDEX IF NOT EXISTS q_fingerprint ON questions(fingerprint);
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
 subject TEXT NOT NULL, topic TEXT NOT NULL, start TEXT, end TEXT, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS event_day ON events(day);
CREATE TABLE IF NOT EXISTS packets (
 day TEXT PRIMARY KEY, body TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issued (
 fingerprint TEXT PRIMARY KEY, question TEXT NOT NULL, day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS results (
 day TEXT NOT NULL, question TEXT NOT NULL, selected TEXT, verdict TEXT NOT NULL,
 evidence TEXT, updated TEXT NOT NULL, PRIMARY KEY(day,question)
);
CREATE TABLE IF NOT EXISTS reports (
 period TEXT PRIMARY KEY, body TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
 key TEXT PRIMARY KEY, kind TEXT NOT NULL, day TEXT NOT NULL,
 state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 lease INTEGER NOT NULL DEFAULT 0, detail TEXT, updated TEXT NOT NULL
);

-- Small generated PDFs only. Large source archives remain outside D1.
CREATE TABLE IF NOT EXISTS files (
 key TEXT PRIMARY KEY, body BLOB NOT NULL, size INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS file_chunks (
 key TEXT NOT NULL, part INTEGER NOT NULL, body BLOB NOT NULL,
 PRIMARY KEY(key,part)
);
CREATE TABLE IF NOT EXISTS question_images (
 id TEXT NOT NULL, part INTEGER NOT NULL, body BLOB NOT NULL,
 PRIMARY KEY(id,part)
);
CREATE TABLE IF NOT EXISTS extraction (
 id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'pending',
 attempts INTEGER NOT NULL DEFAULT 0, retry_at INTEGER NOT NULL DEFAULT 0,
 lease INTEGER NOT NULL DEFAULT 0, detail TEXT, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS extraction_queue ON extraction(state,retry_at,lease);
CREATE TABLE IF NOT EXISTS question_diagrams (
 id TEXT PRIMARY KEY, shapes TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS issued_question ON issued(question);
CREATE TABLE IF NOT EXISTS source_pages (
 doc TEXT NOT NULL, page INTEGER NOT NULL, part INTEGER NOT NULL, body BLOB NOT NULL,
 PRIMARY KEY(doc,page,part)
);
CREATE TABLE IF NOT EXISTS question_refs (
 id TEXT PRIMARY KEY, doc TEXT NOT NULL, page INTEGER NOT NULL,
 number INTEGER NOT NULL, box TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_sources (
 id TEXT PRIMARY KEY, evidence TEXT, source TEXT, updated TEXT
);
CREATE TABLE IF NOT EXISTS collector_cursors (
 chat TEXT PRIMARY KEY, last_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS collector_docs (
 key TEXT PRIMARY KEY, chat TEXT NOT NULL, message INTEGER NOT NULL,
 name TEXT NOT NULL, subject TEXT, kind TEXT, chapter TEXT, sent TEXT NOT NULL,
 cursor INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT 'pending',
 detail TEXT, updated TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS packet_layouts(day TEXT PRIMARY KEY,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS submissions(
 id TEXT PRIMARY KEY, day TEXT NOT NULL, size INTEGER NOT NULL, digest TEXT NOT NULL,
 state TEXT NOT NULL, updated TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS submission_chunks(
 id TEXT NOT NULL, part INTEGER NOT NULL, body BLOB NOT NULL, PRIMARY KEY(id,part)
);
CREATE TABLE IF NOT EXISTS review_items(
 submission TEXT NOT NULL, question TEXT NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(submission,question)
);

CREATE TABLE IF NOT EXISTS archive_files(
 sha256 TEXT PRIMARY KEY,size INTEGER NOT NULL,names TEXT NOT NULL,updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collector_archives(
 key TEXT PRIMARY KEY,sha256 TEXT NOT NULL,updated TEXT NOT NULL
);
