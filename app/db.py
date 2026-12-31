import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def encode(value):
    return json.dumps(value, ensure_ascii=False, default=str)


class Store:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS workers (
                  id TEXT PRIMARY KEY, name TEXT NOT NULL, village TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS patients (
                  id TEXT PRIMARY KEY, worker_id TEXT REFERENCES workers(id),
                  name TEXT NOT NULL, names TEXT NOT NULL, household TEXT NOT NULL,
                  category TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS patient_profiles (
                  patient_id TEXT PRIMARY KEY REFERENCES patients(id),
                  life_stage TEXT NOT NULL, birth_date TEXT,
                  gestational_weeks INTEGER, recorded_on TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, role TEXT NOT NULL,
                  worker_id TEXT, language TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS visits (
                  id TEXT PRIMARY KEY, worker_id TEXT NOT NULL, patient_id TEXT NOT NULL,
                  payload TEXT NOT NULL, transcript TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (
                  id TEXT PRIMARY KEY, worker_id TEXT NOT NULL, patient_id TEXT NOT NULL,
                  due_date TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL,
                  work_type TEXT NOT NULL DEFAULT 'other');
                CREATE TABLE IF NOT EXISTS flags (
                  id TEXT PRIMARY KEY, visit_id TEXT NOT NULL, worker_id TEXT NOT NULL,
                  patient_id TEXT NOT NULL, reason TEXT NOT NULL, evidence_quote TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending', review_note TEXT);
                CREATE TABLE IF NOT EXISTS drafts (
                  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, revision INTEGER NOT NULL,
                  payload TEXT NOT NULL, transcript TEXT NOT NULL, state TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS draft_dialogue (
                  draft_id TEXT PRIMARY KEY REFERENCES drafts(id) ON DELETE CASCADE,
                  prompt TEXT, asked_concern INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS conversation_messages (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  session_id TEXT NOT NULL REFERENCES sessions(id),
                  role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                  text TEXT NOT NULL, state TEXT, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS localized_text (
                  source TEXT NOT NULL, language TEXT NOT NULL, text TEXT NOT NULL,
                  PRIMARY KEY(source,language));
                CREATE TABLE IF NOT EXISTS session_focus (
                  session_id TEXT PRIMARY KEY REFERENCES sessions(id),
                  patient_id TEXT, history_query TEXT);
                CREATE INDEX IF NOT EXISTS conversation_by_session
                  ON conversation_messages(session_id,id);
                CREATE INDEX IF NOT EXISTS patients_by_worker ON patients(worker_id);
                CREATE INDEX IF NOT EXISTS visits_by_worker ON visits(worker_id,patient_id,created DESC);
                CREATE INDEX IF NOT EXISTS tasks_by_worker ON tasks(worker_id,status,due_date);
                CREATE INDEX IF NOT EXISTS flags_by_worker ON flags(worker_id,status);
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_draft
                  ON drafts(session_id) WHERE state='pending';
            """)
            db.execute("BEGIN IMMEDIATE")
            draft_columns = {row["name"] for row in db.execute("PRAGMA table_info(drafts)")}
            if "stage" not in draft_columns:
                db.execute("ALTER TABLE drafts ADD COLUMN stage TEXT NOT NULL DEFAULT 'awaiting_confirmation'")
            if "asked_field" not in draft_columns:
                db.execute("ALTER TABLE drafts ADD COLUMN asked_field TEXT")
            if "work_type" not in {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}:
                db.execute("ALTER TABLE tasks ADD COLUMN work_type TEXT NOT NULL DEFAULT 'other'")
                db.execute("""UPDATE tasks SET work_type=COALESCE((SELECT CASE category
                    WHEN 'pregnancy' THEN 'anc' WHEN 'postnatal' THEN 'postnatal'
                    WHEN 'child' THEN 'child' ELSE 'other' END FROM patients WHERE id=tasks.patient_id),'other')""")
            if not db.execute("SELECT 1 FROM workers LIMIT 1").fetchone():
                self.seed(db)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def seed(self, db):
        db.executemany("INSERT INTO workers VALUES(?,?,?)", [
            ("asha-01", "Savita (fictional)", "Demo Khedgaon"),
            ("asha-02", "Hetal (fictional)", "Demo Rampur"),
        ])
        db.executemany("INSERT INTO patients VALUES(?,?,?,?,?,?)", [
            ("p-01", "asha-01", "Reena Devi", encode(["Reena", "रीना", "રીના"]), "14", "pregnancy"),
            ("p-02", "asha-01", "Kamla Patel", encode(["Kamla", "कमला", "કમલા"]), "09", "postnatal"),
            ("p-03", "asha-01", "Meena Shah", encode(["Meena", "मीना", "મીના"]), "21", "child"),
            ("p-04", "asha-02", "Asha Parmar", encode(["Parmar", "परमार", "પરમાર"]), "03", "pregnancy"),
        ])
        day = today()
        db.executemany("INSERT INTO tasks(id,worker_id,patient_id,due_date,reason,status,work_type) VALUES(?,?,?,?,?,?,?)", [
            ("task-01", "asha-01", "p-01", str(day), "ANC follow-up", "pending", "anc"),
            ("task-02", "asha-01", "p-02", str(day - timedelta(days=1)), "Postnatal follow-up", "pending", "postnatal"),
            ("task-03", "asha-01", "p-03", str(day + timedelta(days=1)), "Child visit", "pending", "child"),
            ("task-04", "asha-02", "p-04", str(day), "ANC follow-up", "pending", "anc"),
        ])
        previous = {"visit_type": "anc", "visit_date": str(day - timedelta(days=7)),
                    "observations": "Worker reported no new concerns at this visit.",
                    "bp_systolic": 120, "bp_diastolic": 80, "weight_kg": 58,
                    "next_visit_date": str(day), "next_visit_reason": "ANC follow-up", "flags": []}
        db.execute("INSERT INTO visits VALUES(?,?,?,?,?,?)", (
            "visit-seed-01", "asha-01", "p-01", encode(previous),
            "Synthetic prior visit: BP 120/80, weight 58 kg. No new concerns reported.", time.time() - 604800))

    def rows(self, query, args=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(query, args).fetchall()]

    def session(self, worker_id, language, role="worker"):
        sid, token = secrets.token_urlsafe(20), secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (
                sid, hashlib.sha256(token.encode()).hexdigest(), role, worker_id,
                language, time.time() + 8 * 3600))
        return {"session_id": sid, "token": token, "role": role, "language": language}

    def authenticate(self, sid, token):
        rows = self.rows("SELECT * FROM sessions WHERE id=? AND expires>?", (sid, time.time()))
        if not rows or not secrets.compare_digest(rows[0]["token_hash"], hashlib.sha256(token.encode()).hexdigest()):
            return None
        return rows[0]

    def conversation(self, sid):
        return self.rows("SELECT role,text,state FROM conversation_messages WHERE session_id=? ORDER BY id", (sid,))

    def record_exchange(self, sid, text, reply):
        with self.connect() as db:
            db.executemany("INSERT INTO conversation_messages(session_id,role,text,state,created) VALUES(?,?,?,?,?)", [
                (sid, "user", text, None, time.time()),
                (sid, "assistant", reply["text"], reply.get("state"), time.time()),
            ])

    def context(self, worker_id):
        patients = self.rows("""SELECT p.*,r.life_stage,r.birth_date,r.gestational_weeks,r.recorded_on
            FROM patients p LEFT JOIN patient_profiles r ON r.patient_id=p.id
            WHERE p.worker_id=? ORDER BY p.id""", (worker_id,))
        for p in patients:
            p["names"] = json.loads(p["names"])
        visits = self.rows("""SELECT * FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY patient_id ORDER BY json_extract(payload, '$.visit_date') DESC, created DESC) AS rn
            FROM visits WHERE worker_id=?) WHERE rn<=3 ORDER BY created DESC""", (worker_id,))
        for v in visits:
            v["payload"] = json.loads(v["payload"])
        return {"today": str(today()), "patients": patients, "visits": visits,
                "tasks": self.rows("SELECT * FROM tasks WHERE worker_id=?", (worker_id,))}

    def focus(self, sid):
        rows = self.rows("SELECT patient_id,history_query FROM session_focus WHERE session_id=?", (sid,))
        if not rows:
            return {"patient_id": None, "history_query": None}
        return {"patient_id": rows[0]["patient_id"],
                "history_query": json.loads(rows[0]["history_query"]) if rows[0]["history_query"] else None}

    def set_focus(self, sid, patient_id, history_query=None):
        with self.connect() as db:
            db.execute("""INSERT INTO session_focus(session_id,patient_id,history_query) VALUES(?,?,?)
                ON CONFLICT(session_id) DO UPDATE SET patient_id=excluded.patient_id,history_query=excluded.history_query""",
                (sid, patient_id, encode(history_query) if history_query else None))

    def patient_history(self, worker_id, patient_id, query):
        conditions = ["worker_id=?", "patient_id=?"]
        args = [worker_id, patient_id]
        for field, operator in (("start_date", ">="), ("end_date", "<="), ("before_date", "<")):
            if query.get(field):
                conditions.append(f"json_extract(payload,'$.visit_date') {operator} ?")
                args.append(str(query[field]))
        if query.get("recorded_only") and query.get("field") != "all":
            fields = {"blood_pressure": ("bp_systolic", "bp_diastolic"), "weight_kg": ("weight_kg",),
                      "gestational_weeks": ("gestational_weeks",), "hemoglobin_g_dl": ("hemoglobin_g_dl",)}[query["field"]]
            conditions.extend(f"json_extract(payload,'$.{field}') IS NOT NULL" for field in fields)
        where = " AND ".join(conditions)
        limit = 1 if query["mode"] == "latest" else 2 if query["mode"] == "compare" else query["limit"]
        offset = query.get("offset", 0)
        with self.connect() as db:
            total = db.execute(f"SELECT COUNT(*) FROM visits WHERE {where}", args).fetchone()[0]
            rows = db.execute(f"""SELECT * FROM visits WHERE {where}
                ORDER BY json_extract(payload,'$.visit_date') DESC,created DESC,id DESC LIMIT ? OFFSET ?""",
                [*args, limit, offset]).fetchall()
        visits = [dict(row) for row in rows]
        for visit in visits:
            visit["payload"] = json.loads(visit["payload"])
        return visits, total, offset + len(visits) < total
