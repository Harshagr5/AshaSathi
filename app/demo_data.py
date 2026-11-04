"""Fictional ASHA cases informed by public role descriptions, never patient data.

Dates are illustrative appointments, not generated clinical schedules or advice.
The explicit seed command appends these records; normal test databases stay small.
"""
from datetime import timedelta
import time

from app.db import encode, today


PROGRAMS = [
    ("anc", "pregnancy", "ANC appointment and birth-preparedness follow-up", 0,
     "गर्भवती महिला ने एएनसी अपॉइंटमेंट की जानकारी मांगी। परिवार के साथ स्वास्थ्य केंद्र तक पहुंचने की व्यवस्था पर बात हुई।",
     "परिवार ने बताया कि एएनसी पर्ची उपलब्ध है। अगली जांच के लिए एएनएम से मिलने की योजना बनाई।", None),
    ("postnatal", "postnatal", "Postnatal home visit", 1,
     "प्रसव के बाद मां से मुलाकात की। मां ने आराम और परिवार के सहयोग के बारे में बताया।",
     "मां ने बताया कि घर में सहयोग मिल रहा है। प्रसवोत्तर जांच के लिए स्वास्थ्य केंद्र का समय पूछा।", None),
    ("child", "child", "Newborn home-care follow-up (HBNC)", -1,
     "नवजात की मां से घर पर मुलाकात की। मां ने बताया कि बच्चा दूध पी रहा है।",
     "मां ने बताया कि बच्चा आज दूध नहीं पी रहा और पहले से कम सक्रिय है।", "बच्चे के दूध न पीने और कम सक्रिय होने की रिपोर्ट"),
    ("immunization", "child", "Immunization session reminder and attendance support", 0,
     "परिवार को एएनएम के टीकाकरण सत्र का स्थान और समय बताया। टीकाकरण कार्ड साथ लाने को कहा।",
     "परिवार पिछले टीकाकरण सत्र में नहीं पहुंच पाया। अगले सत्र में पहुंचने के लिए याद दिलाने का अनुरोध किया।", None),
    ("nutrition", "child", "Young-child nutrition and Anganwadi growth-check follow-up", 1,
     "बच्चे की मां से पूरक आहार और आंगनवाड़ी की वृद्धि जांच के बारे में बात की।",
     "मां ने बताया कि बच्चा तीन दिन से पहले से कम खा रहा है। आंगनवाड़ी की जांच में पहुंचने में मदद मांगी।", "बच्चे के कम खाने की रिपोर्ट और जांच तक पहुंचने में सहायता"),
    ("family_planning", "family_planning", "Family-planning counselling appointment support", 2,
     "दंपती ने परिवार नियोजन के विकल्पों के बारे में जानकारी मांगी। एएनएम से परामर्श लेने की जानकारी दी।",
     "दंपती ने परामर्श के लिए समय मांगा। किसी विधि या दवा का चयन दर्ज नहीं किया गया।", None),
    ("tb_support", "tb_support", "TB treatment adherence and facility follow-up support", 0,
     "परिवार ने पहले से चल रहे टीबी उपचार की फॉलो-अप पर्ची दिखाई। दवा लेने की नियमितता के बारे में पूछा।",
     "व्यक्ति ने बताया कि पिछले दो दिन की निर्धारित दवा छूट गई। स्वास्थ्य केंद्र से संपर्क कराने में मदद मांगी।", "टीबी उपचार में निर्धारित खुराक छूटने की रिपोर्ट"),
    ("ncd_followup", "ncd_followup", "NCD screening-clinic attendance and follow-up support", -2,
     "व्यक्ति ने एएनएम की पिछली रक्तचाप जांच की पर्ची दिखाई। स्वास्थ्य केंद्र के फॉलो-अप का समय समझाया।",
     "व्यक्ति नियोजित स्वास्थ्य केंद्र जांच में नहीं पहुंच पाया। अगली मुलाकात में पहुंचने की व्यवस्था पर बात की।", None),
    ("adolescent", "adolescent", "Adolescent nutrition and health-session follow-up", 3,
     "किशोरी से स्कूल के स्वास्थ्य और पोषण सत्र में भाग लेने के बारे में बात की।",
     "किशोरी और परिवार ने अगले स्वास्थ्य सत्र की जानकारी मांगी। व्यक्तिगत सवालों के लिए स्वास्थ्य कर्मी से मिलने का अनुरोध किया।", None),
    ("community_health", "community_health", "Household sanitation and safe-water follow-up", 1,
     "परिवार से स्वच्छता और सुरक्षित पेयजल की उपलब्धता पर बात की। गांव की समिति की बैठक की जानकारी दी।",
     "परिवार ने बताया कि पेयजल की आपूर्ति रुक रही है। गांव की स्वास्थ्य और स्वच्छता समिति तक जानकारी पहुंचाने का अनुरोध किया।", "पेयजल की आपूर्ति की समस्या पर समुदाय-स्तर की सहायता"),
    ("referral", "other", "Referral appointment and transport-access follow-up", 0,
     "परिवार ने स्वास्थ्य केंद्र की रेफरल पर्ची दिखाई। अस्पताल तक पहुंचने की व्यवस्था पर चर्चा हुई।",
     "परिवार ने बताया कि वाहन की व्यवस्था न होने से रेफरल अपॉइंटमेंट छूट गया। संपर्क कराने में मदद मांगी।", "रेफरल अपॉइंटमेंट में पहुंचने की बाधा"),
    ("other", "other", "Reported illness follow-up", 2,
     "व्यक्ति ने पिछले बुखार के बाद स्वास्थ्य केंद्र जाने की बात बताई। किसी दवा या निदान का विवरण दर्ज नहीं किया।",
     "व्यक्ति ने बताया कि तबीयत में सुधार है। परिवार ने अगली निर्धारित मुलाकात की तारीख पूछी।", None),
]

# English, Hindi, Gujarati. These are invented identities, not sourced people.
PEOPLE = {
    "asha-01": [
        ("Pooja Sharma", "पूजा शर्मा", "પૂજા શર્મા"), ("Nisha Kumar", "निशा कुमार", "નિશા કુમાર"),
        ("Aarav Singh", "आरव सिंह", "આરવ સિંહ"), ("Saanvi Verma", "सान्वी वर्मा", "સાન્વી વર્મા"),
        ("Ishan Das", "इशान दास", "ઇશાન દાસ"), ("Suman Yadav", "सुमन यादव", "સુમન યાદવ"),
        ("Ramesh Lal", "रमेश लाल", "રમેશ લાલ"), ("Shanti Devi", "शांति देवी", "શાંતિ દેવી"),
        ("Anjali Roy", "अंजली राय", "અંજલી રાય"), ("Kavita Sen", "कविता सेन", "કવિતા સેન"),
        ("Mohan Rao", "मोहन राव", "મોહન રાવ"), ("Ritu Saha", "रितु साहा", "રિતુ સાહા"),
    ],
    "asha-02": [
        ("Jigna Desai", "जिग्ना देसाई", "જિગ્ના દેસાઈ"), ("Bhavna Shah", "भावना शाह", "ભાવના શાહ"),
        ("Dev Patel", "देव पटेल", "દેવ પટેલ"), ("Kavya Joshi", "काव्या जोशी", "કાવ્યા જોશી"),
        ("Mihir Vyas", "मिहिर व्यास", "મિહિર વ્યાસ"), ("Falguni Mehta", "फाल्गुनी मेहता", "ફાલ્ગુની મહેતા"),
        ("Ketan Dave", "केतन दवे", "કેતન દવે"), ("Ranjana Solanki", "रंजना सोलंकी", "રંજના સોલંકી"),
        ("Hina Chaudhary", "हिना चौधरी", "હિના ચૌધરી"), ("Jyoti Parmar", "ज्योति परमार", "જ્યોતિ પરમાર"),
        ("Prakash Rana", "प्रकाश राणा", "પ્રકાશ રાણા"), ("Rekha Trivedi", "रेखा त्रिवेदी", "રેખા ત્રિવેદી"),
    ],
}


def seed_extended_demo(store):
    day = today()
    counts = {"patients": 0, "visits": 0, "tasks": 0, "flags": 0}
    with store.connect() as db:
        for worker_id, people in PEOPLE.items():
            if not db.execute("SELECT 1 FROM workers WHERE id=?", (worker_id,)).fetchone():
                raise ValueError(f"Expected existing demo worker {worker_id}")
            for index, (program, names) in enumerate(zip(PROGRAMS, people)):
                work_type, category, reason, due_offset, first, latest, concern = program
                person_id = f"demo-v2-{worker_id}-{work_type}"
                house = str(30 + index)
                existing = db.execute("SELECT worker_id FROM patients WHERE id=?", (person_id,)).fetchone()
                if existing and existing["worker_id"] != worker_id:
                    raise ValueError("Demo ID belongs to another worker; no data changed")
                # Full names and first names in three scripts support natural calls.
                aliases = [names[0].split()[0], names[1].split()[0], names[2].split()[0], *names]
                counts["patients"] += db.execute("INSERT OR IGNORE INTO patients VALUES(?,?,?,?,?,?)", (
                    person_id, worker_id, names[0], encode(aliases), house, category)).rowcount
                first_day, latest_day = day - timedelta(days=12-index%3), day - timedelta(days=5-index%2)
                due = day + timedelta(days=due_offset)
                for number, visit_day, note in [(1, first_day, first), (2, latest_day, latest)]:
                    visit_id = person_id + f"-visit-{number}"
                    evidence = latest if number == 2 and concern else None
                    visit = {"visit_type": work_type, "visit_date": str(visit_day), "observations": note,
                             "bp_systolic": None, "bp_diastolic": None, "weight_kg": None,
                             "next_visit_date": str(latest_day if number == 1 else due),
                             "next_visit_reason": reason,
                             "flags": [{"reason": concern, "evidence_quote": evidence}] if evidence else []}
                    transcript = f"{names[1]}, घर {house}। {note} अगली विजिट {visit['next_visit_date']}।"
                    counts["visits"] += db.execute("INSERT OR IGNORE INTO visits VALUES(?,?,?,?,?,?)", (
                        visit_id, worker_id, person_id, encode(visit), transcript,
                        time.time() - (day-visit_day).days*86400 - index)).rowcount
                    if evidence:
                        status = "follow_up" if work_type == "tb_support" else "reviewed" if work_type == "community_health" else "pending"
                        review_note = "स्वास्थ्य केंद्र के साथ संपर्क और अगली मुलाकात की व्यवस्था की जांच करें।" if status == "follow_up" else "समिति तक जानकारी पहुंचाने की पुष्टि की गई।" if status == "reviewed" else None
                        counts["flags"] += db.execute("INSERT OR IGNORE INTO flags VALUES(?,?,?,?,?,?,?,?)", (
                            person_id+"-flag", visit_id, worker_id, person_id, concern, evidence, status, review_note)).rowcount
                for suffix, task_day, status in [("previous", first_day, "completed"), ("next", due, "pending")]:
                    counts["tasks"] += db.execute("INSERT OR IGNORE INTO tasks(id,worker_id,patient_id,due_date,reason,status,work_type) VALUES(?,?,?,?,?,?,?)", (
                        person_id+"-task-"+suffix, worker_id, person_id, str(task_day), reason, status, work_type)).rowcount
    return counts
