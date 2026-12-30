"""Idempotent sample visits, anchored to an explicit India calendar date.

Only three existing fictional worker display names change. Other records are
preserved. Added observations are illustrative, not care-scheduling guidance.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.db import encode, today

SHOWCASE = (
    ('asha-178', 'Hema', 'hi-IN', 'रीना', ['Reena', 'रीना', 'રીના'], '8', 'pregnancy', 'anc'),
    ('asha-179', 'Rekha', 'gu-IN', 'કાવ્યા', ['Kavya', 'काव्या', 'કાવ્યા'], '5', 'pregnancy', 'anc'),
    ('asha-180', 'Madhuri', 'hi-IN', 'आरुष', ['Aarush', 'आरुष', 'આરુષ'], '7', 'child', 'child'),
)


def seed_showcase(store, anchor=None):
    day = anchor or today()
    counts = dict(patients=0, profiles=0, visits=0, tasks=0)
    with store.connect() as db:
        # Validate before making any changes. Network seeding is a separate action.
        for wid, *_ in SHOWCASE:
            if not db.execute('SELECT 1 FROM workers WHERE id=?', (wid,)).fetchone():
                raise ValueError('Seed the four-village network before the showcase.')
        for wid, name, language, pname, aliases, house, category, work in SHOWCASE:
            db.execute('UPDATE workers SET name=? WHERE id=?', (name, wid))
            if name == 'Hema':
                db.execute('UPDATE workers SET village=? WHERE id=?', ('Demo Ramgarh', wid))
            pid = 'showcase-v1-' + wid
            counts['patients'] += db.execute('INSERT OR IGNORE INTO patients VALUES(?,?,?,?,?,?)',
                (pid, wid, pname, encode(aliases), house, category)).rowcount
            birth = day - timedelta(days=110 if work == 'child' else 25 * 365)
            counts['profiles'] += db.execute('INSERT OR IGNORE INTO patient_profiles VALUES(?,?,?,?,?)',
                (pid, 'infant' if work == 'child' else 'pregnancy', str(birth), 24 if work == 'anc' else None, str(day))).rowcount
            # Extend all 13 assigned people across the preceding month. Newborn
            # records are clipped to their actual fictional birth date.
            people = db.execute('''SELECT p.*,r.birth_date FROM patients p LEFT JOIN
                patient_profiles r ON r.patient_id=p.id WHERE worker_id=? ORDER BY p.id''', (wid,)).fetchall()
            for index, person in enumerate(people):
                patient = person['id']
                main = patient == pid
                kind = work if main else patient.removeprefix('network-v1-'+wid+'-')
                reason = {'anc': 'ANC appointment and birth-preparedness follow-up', 'child': 'Newborn home-care follow-up (HBNC)'}.get(kind)
                prior = db.execute('SELECT reason FROM tasks WHERE patient_id=? LIMIT 1', (patient,)).fetchone()
                reason = reason or (prior['reason'] if prior else 'Follow-up visit')
                note = ('નિયમિત મુલાકાત નોંધાઈ. પરિવારે કોઈ નવી તકલીફ જણાવી નથી.' if language == 'gu-IN'
                        else 'नियमित मुलाकात दर्ज की। परिवार ने कोई नई परेशानी नहीं बताई।')
                # Cache exact translations, keeping stored observation/evidence unchanged.
                translations = {'hi-IN': 'नियमित मुलाकात दर्ज की। परिवार ने कोई नई परेशानी नहीं बताई।',
                    'gu-IN': 'નિયમિત મુલાકાત નોંધાઈ. પરિવારે કોઈ નવી તકલીફ જણાવી નથી.',
                    'en-IN': 'Routine visit recorded. The family reported no new concern.'}
                for lang, translated in translations.items():
                    db.execute('INSERT OR IGNORE INTO localized_text VALUES(?,?,?)', (note, lang, translated))
                for offset in (30, 21, 14, 7):
                    visit_day = day - timedelta(days=offset)
                    if person['birth_date'] and visit_day < datetime.fromisoformat(person['birth_date']).date():
                        continue
                    vid = f'showcase-v1-{patient}-{visit_day}'
                    due = visit_day + timedelta(days=7)
                    payload = dict(visit_type=kind, visit_date=str(visit_day), observations=note,
                        bp_systolic=120 if main and work == 'anc' else None,
                        bp_diastolic=80 if main and work == 'anc' else None,
                        weight_kg=58 if main and work == 'anc' else None,
                        next_visit_date=str(due), next_visit_reason=reason, flags=[])
                    stamp = datetime.combine(visit_day, time(10, index % 60), ZoneInfo('Asia/Kolkata')).timestamp()
                    counts['visits'] += db.execute('INSERT OR IGNORE INTO visits VALUES(?,?,?,?,?,?)',
                        (vid, wid, patient, encode(payload), note, stamp)).rowcount
                    counts['tasks'] += db.execute('INSERT OR IGNORE INTO tasks VALUES(?,?,?,?,?,?,?)',
                        (vid+'-done', wid, patient, str(visit_day), reason, 'completed', kind)).rowcount
                # Today plus a spread over the next two weeks, rather than a
                # single date or completed visits fabricated in the future.
                offsets = (0, 3, 10) if main else (1 + index % 14,)
                for offset in offsets:
                    due = str(day + timedelta(days=offset))
                    if db.execute('''SELECT 1 FROM tasks WHERE worker_id=? AND patient_id=?
                        AND due_date=? AND reason=? AND status='pending' AND work_type=?''',
                        (wid, patient, due, reason, kind)).fetchone():
                        continue
                    counts['tasks'] += db.execute('INSERT OR IGNORE INTO tasks VALUES(?,?,?,?,?,?,?)',
                        (f'showcase-v1-{patient}-{due}-planned', wid, patient, due, reason, 'pending', kind)).rowcount
    return counts
