"""Back up the local DB and add Hema, Rekha and Madhuri's submission records."""
import json
import sqlite3
import time
from pathlib import Path
from app.config import Settings
from app.db import Store, today
from app.showcase_data import SHOWCASE, seed_showcase

if __name__ == '__main__':
    store = Store(Settings().database)
    backup = Path('work/backups') / f'before-showcase-{time.time_ns()}.sqlite3'
    backup.parent.mkdir(parents=True, exist_ok=True)
    with store.connect() as source, sqlite3.connect(backup) as target:
        source.backup(target)
    added = seed_showcase(store)
    print(json.dumps({'anchor': str(today()), 'added': added, 'backup': str(backup),
        'workers': [{'id': w[0], 'name': w[1], 'language': w[2]} for w in SHOWCASE]}, indent=2))
