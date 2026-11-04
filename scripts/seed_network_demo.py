"""Back up and append the fictional 180-worker network to the local database."""
import json
import sqlite3
import time
from pathlib import Path

from app.config import Settings
from app.db import Store
from app.network_demo import seed_network_demo


if __name__ == '__main__':
    store = Store(Settings().database)
    backup = Path('work/backups') / f'before-network-{time.time_ns()}.sqlite3'
    backup.parent.mkdir(parents=True, exist_ok=True)
    with store.connect() as source, sqlite3.connect(backup) as target:
        source.backup(target)
    added = seed_network_demo(store)
    totals = {t: store.rows('SELECT COUNT(*) AS n FROM ' + t)[0]['n'] for t in ['workers', 'patients', 'visits', 'tasks', 'flags']}
    villages = store.rows('SELECT village,COUNT(*) AS workers FROM workers GROUP BY village ORDER BY village')
    print(json.dumps({'added': added, 'totals': totals, 'villages': villages, 'backup': str(backup)}, ensure_ascii=False, indent=2))
