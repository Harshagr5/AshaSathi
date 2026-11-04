"""Seed a reproducible synthetic worker, patient and visit network."""
from datetime import date, timedelta
import time

from app.db import encode, today
from app.demo_data import PROGRAMS, seed_extended_demo


VILLAGES = ('Demo Khedgaon', 'Demo Rampur', 'Demo Sonapur', 'Demo Ambapara')
FEMALE = [
    ('Anita', 'अनीता', 'અનીતા'), ('Sunita', 'सुनीता', 'સુનીતા'),
    ('Geeta', 'गीता', 'ગીતા'), ('Kiran', 'किरण', 'કિરણ'),
    ('Lata', 'लता', 'લતા'), ('Rupa', 'रूपा', 'રૂપા'),
    ('Seema', 'सीमा', 'સીમા'), ('Rekha', 'रेखा', 'રેખા'),
    ('Neha', 'नेहा', 'નેહા'), ('Aarti', 'आरती', 'આરતી'),
    ('Maya', 'माया', 'માયા'), ('Kusum', 'कुसुम', 'કુસુમ'),
    ('Usha', 'उषा', 'ઉષા'), ('Deepa', 'दीपा', 'દીપા'),
    ('Rani', 'रानी', 'રાની'), ('Pallavi', 'पल्लवी', 'પલ્લવી'),
    ('Mamta', 'ममता', 'મમતા'), ('Rachna', 'रचना', 'રચના'),
]
MALE = [('Aarav', 'आरव', 'આરવ'), ('Dev', 'देव', 'દેવ'),
        ('Ishan', 'इशान', 'ઇશાન'), ('Rohan', 'रोहन', 'રોહન'),
        ('Ketan', 'केतन', 'કેતન'), ('Mohan', 'मोहन', 'મોહન'),
        ('Nitin', 'नितिन', 'નિતિન'), ('Ramesh', 'रमेश', 'રમેશ')]
SURNAMES = [('Sharma', 'शर्मा', 'શર્મા'), ('Patel', 'पटेल', 'પટેલ'),
            ('Verma', 'वर्मा', 'વર્મા'), ('Shah', 'शाह', 'શાહ'),
            ('Yadav', 'यादव', 'યાદવ'), ('Desai', 'देसाई', 'દેસાઈ'),
            ('Joshi', 'जोशी', 'જોશી'), ('Singh', 'सिंह', 'સિંહ'),
            ('Mehta', 'मेहता', 'મહેતા'), ('Parmar', 'परमार', 'પરમાર')]
ROUTINE = {
    'child': 'मां ने बताया कि बच्चा दूध पी रहा है और पहले की तरह सक्रिय है। घर पर देखभाल की मुलाकात दर्ज की।',
    'nutrition': 'मां से बच्चे के पूरक आहार और आंगनवाड़ी में वृद्धि की जांच में पहुंचने के बारे में बात हुई।',
    'tb_support': 'व्यक्ति ने बताया कि निर्धारित टीबी की दवा नियमित ले रहा है। स्वास्थ्य केंद्र की अगली मुलाकात की जानकारी पूछी।',
    'community_health': 'परिवार से घर की साफ-सफाई और सुरक्षित पीने के पानी की उपलब्धता पर बात हुई। कोई नई परेशानी नहीं बताई।',
    'referral': 'परिवार ने रेफरल पर्ची दिखाई। अस्पताल के अपॉइंटमेंट तक पहुंचने के लिए वाहन की व्यवस्था पर बात हुई।',
}


def profile(day, serial, work_type):
    stage = {'anc': 'pregnancy', 'postnatal': 'postnatal', 'child': 'newborn',
             'immunization': 'infant', 'nutrition': 'child', 'adolescent': 'adolescent',
             'ncd_followup': 'older_adult'}.get(work_type, 'adult')
    age = {'pregnancy': 22 + serial % 13, 'postnatal': 24 + serial % 12,
           'child': 2 + serial % 3, 'adolescent': 13 + serial % 5,
           'older_adult': 60 + serial % 16, 'adult': 28 + serial % 25}.get(stage)
    if stage == 'newborn':
        birth = day - timedelta(days=8 + serial % 18)
    elif stage == 'infant':
        birth = day - timedelta(days=90 + serial % 210)
    else:
        try:
            birth = day.replace(year=day.year - age)
        except ValueError:
            birth = day.replace(year=day.year - age, day=28)
    return stage, str(birth), 14 + serial % 20 if stage == 'pregnancy' else None, str(day)


def seed_network_demo(store, total_workers=180):
    if not 4 <= total_workers <= 200:
        raise ValueError('Use 4–200 workers for the bounded local demo.')
    counts = {'workers': 0, **seed_extended_demo(store), 'profiles': 0}
    day = today()
    with store.connect() as db:
        for serial in range(1, total_workers + 1):
            worker_id = f'asha-{serial:02d}'
            if serial <= 2:
                continue
            first = FEMALE[(serial - 3) % len(FEMALE)][0]
            last = SURNAMES[((serial - 3) // len(FEMALE)) % len(SURNAMES)][0]
            existing = db.execute('SELECT village FROM workers WHERE id=?', (worker_id,)).fetchone()
            village = VILLAGES[(serial - 1) % 4]
            # Preserve the showcase village assignment when reapplying the base seed.
            if worker_id == 'asha-178' and existing and existing['village'] == 'Demo Ramgarh':
                village = existing['village']
            if existing and existing['village'] != village:
                raise ValueError(f'{worker_id} already belongs to another village; existing records retained.')
            counts['workers'] += db.execute('INSERT OR IGNORE INTO workers VALUES(?,?,?)',
                (worker_id, first + ' ' + last + ' (fictional)', village)).rowcount
            for index, (work, category, reason, _, first_note, concern_note, concern) in enumerate(PROGRAMS):
                pid = f'network-v1-{worker_id}-{work}'
                bank = FEMALE if index in (0, 1, 5, 8) or serial % 2 else MALE
                given = bank[(serial + index) % len(bank)]
                surname = SURNAMES[(serial + index // 3) % len(SURNAMES)]
                names = [given[i] + ' ' + surname[i] for i in range(3)]
                aliases = [*given, *names]
                house = str(100 * ((serial - 1) // 4 + 1) + (1 if index == 2 else index))
                counts['patients'] += db.execute('INSERT OR IGNORE INTO patients VALUES(?,?,?,?,?,?)',
                    (pid, worker_id, names[0], encode(aliases), house, category)).rowcount
                counts['profiles'] += db.execute('INSERT OR IGNORE INTO patient_profiles VALUES(?,?,?,?,?)',
                    (pid, *profile(day, serial, work))).rowcount
                # Two observed visits, then a pending illustrative appointment.
                # Newborn visits must occur after birth; dates are sample data,
                # not an automatically prescribed care schedule.
                recent = day - timedelta(days=1 + (serial + index) % 4)
                previous = recent - timedelta(days=3)
                due = day + timedelta(days=(-2, 0, 1, 2, 3)[(serial + index) % 5])
                flagged = bool(concern and (serial + index) % 11 == 0)
                latest = concern_note if flagged or not concern else ROUTINE[work]
                if work == 'child':
                    previous = max(previous, day - timedelta(days=7 + serial % 18))
                for number, visit_day, note in [(1, previous, first_note), (2, recent, latest)]:
                    vid = pid + f'-visit-{number}'
                    evidence = note if number == 2 and flagged else None
                    next_day = recent if number == 1 else due
                    payload = {'visit_type': work, 'visit_date': str(visit_day), 'observations': note,
                               'bp_systolic': None, 'bp_diastolic': None, 'weight_kg': None,
                               'next_visit_date': str(next_day), 'next_visit_reason': reason,
                               'flags': [{'reason': concern, 'evidence_quote': evidence}] if evidence else []}
                    transcript = f'{names[1]}, घर {house}। {note} अगली मुलाकात {next_day}।'
                    counts['visits'] += db.execute('INSERT OR IGNORE INTO visits VALUES(?,?,?,?,?,?)',
                        (vid, worker_id, pid, encode(payload), transcript,
                         time.time() - (day - visit_day).days * 86400 - serial * 12 - index)).rowcount
                    if evidence:
                        status = ('pending', 'pending', 'pending', 'follow_up', 'reviewed')[serial % 5]
                        review = 'स्वास्थ्य केंद्र से संपर्क और अगली मुलाकात की व्यवस्था की जांच करें।' if status == 'follow_up' else 'रिपोर्ट की समीक्षा दर्ज की गई।' if status == 'reviewed' else None
                        counts['flags'] += db.execute('INSERT OR IGNORE INTO flags VALUES(?,?,?,?,?,?,?,?)',
                            (pid + '-flag', vid, worker_id, pid, concern, evidence, status, review)).rowcount
                for suffix, date, status in [('previous', previous, 'completed'), ('next', due, 'pending')]:
                    counts['tasks'] += db.execute('INSERT OR IGNORE INTO tasks(id,worker_id,patient_id,due_date,reason,status,work_type) VALUES(?,?,?,?,?,?,?)',
                        (pid + '-task-' + suffix, worker_id, pid, str(date), reason, status, work)).rowcount
        # Add care profiles to the existing sample cases without changing names,
        # assignments, original observations or dates.
        for row in db.execute("SELECT id,category FROM patients WHERE id NOT LIKE 'network-v1-%'").fetchall():
            work = next((p[0] for p in PROGRAMS if row['id'].endswith('-' + p[0])),
                        {'pregnancy': 'anc', 'postnatal': 'postnatal', 'child': 'nutrition'}.get(row['category'], 'other'))
            details = list(profile(day, 1, work))
            if work in ('child', 'immunization'):
                first = db.execute("SELECT MIN(json_extract(payload,'$.visit_date')) AS day FROM visits WHERE patient_id=?", (row['id'],)).fetchone()['day']
                if first:
                    birth = min(date.fromisoformat(details[1]), date.fromisoformat(first) - timedelta(days=4))
                    details[1] = str(birth)
                    details[0] = 'newborn' if (day - birth).days < 28 else 'infant' if (day - birth).days < 365 else 'child'
            counts['profiles'] += db.execute('INSERT OR IGNORE INTO patient_profiles VALUES(?,?,?,?,?)',
                (row['id'], *details)).rowcount
    return counts
