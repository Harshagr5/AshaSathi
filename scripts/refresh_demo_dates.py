"""Refresh seeded dates in the existing local demo, preserving manually entered visits."""
import sqlite3
import tempfile
import time
from pathlib import Path

from app.config import Settings
from app.db import Store, today
from app.network_demo import seed_network_demo
from app.showcase_data import seed_showcase


def refresh(path):
    with tempfile.TemporaryDirectory() as folder:
        reference = Store(Path(folder) / "reference.db")
        seed_network_demo(reference)
        seed_showcase(reference)
        backup = path.parent / 'backups' / f'before-refresh-{time.time_ns()}.sqlite3'
        backup.parent.mkdir(exist_ok=True)
        with sqlite3.connect(path) as db:
            with sqlite3.connect(backup) as dest:
                db.backup(dest)
            print("Backup", backup)
            db.execute("ATTACH DATABASE ? AS sample", (str(reference.path),))
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT id FROM sample.patients EXCEPT SELECT id FROM main.patients").fetchone():
                raise ValueError("Seed the full demo network and showcase before refreshing.")
            db.execute("""UPDATE main.visits AS v SET payload=s.payload, transcript=s.transcript, created=s.created
                FROM sample.visits s WHERE s.id=v.id AND s.patient_id=v.patient_id
                AND s.id NOT LIKE 'showcase-%' AND s.payload<>v.payload""")
            db.execute("""UPDATE main.tasks AS t SET due_date=s.due_date FROM sample.tasks s
                WHERE t.id=s.id AND t.patient_id=s.patient_id AND t.status=s.status
                AND t.due_date<>s.due_date""")
            # Only replace generated plans whose dates still agree with their original IDs.
            db.execute("""DELETE FROM main.tasks WHERE status='pending'
                AND id='showcase-v1-'||patient_id||'-'||due_date||'-planned'
                AND id NOT IN (SELECT id FROM sample.tasks)""")
            db.execute("""INSERT OR IGNORE INTO main.tasks SELECT s.* FROM sample.tasks s
                WHERE s.id LIKE 'showcase-%' AND NOT EXISTS
                (SELECT 1 FROM main.tasks t WHERE t.patient_id=s.patient_id AND t.due_date=s.due_date
                AND t.reason=s.reason AND t.status=s.status)""")
            db.execute("""INSERT OR IGNORE INTO main.visits SELECT * FROM sample.visits
                WHERE id LIKE 'showcase-%'""")
            db.execute("""UPDATE main.patient_profiles SET recorded_on=?
                WHERE gestational_weeks IS NOT NULL AND patient_id IN (SELECT id FROM sample.patients)""",
                (str(today()),))
            if db.execute("PRAGMA main.foreign_key_check").fetchone():
                raise ValueError("Broken record link")
            print(today(), db.execute("""SELECT count(DISTINCT worker_id),count(*) FROM main.tasks
                WHERE due_date=? AND status='pending'""", (str(today()),)).fetchone())


if __name__ == '__main__':
    refresh(Settings().database)
