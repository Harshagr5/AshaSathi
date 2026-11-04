"""Language-specific presentation; source records and evidence stay unchanged."""
import re


# Exact translations of the demo's work descriptions, never replacements based
# solely on a care category (which would lose custom appointment details).
PHRASES = [
    ("ANC follow-up", "गर्भावस्था की जांच का फॉलो-अप", "ગર્ભાવસ્થાની તપાસનું ફોલો-અપ"),
    ("Postnatal follow-up", "प्रसव के बाद की देखभाल का फॉलो-अप", "પ્રસૂતિ પછીની સંભાળનું ફોલો-અપ"),
    ("Child visit", "बच्चे की देखभाल के लिए घर की विजिट", "બાળકની સંભાળ માટે ઘરની મુલાકાત"),
    ("Child follow-up", "बच्चे की देखभाल का फॉलो-अप", "બાળકની સંભાળનું ફોલો-અપ"),
    ("Follow-up", "फॉलो-अप", "ફોલો-અપ"),
    ("ANC appointment and birth-preparedness follow-up", "गर्भावस्था की जांच के अपॉइंटमेंट और प्रसव की तैयारी का फॉलो-अप", "ગર્ભાવસ્થાની તપાસના સમય અને પ્રસૂતિની તૈયારીનું ફોલો-અપ"),
    ("Postnatal home visit", "प्रसव के बाद मां की देखभाल के लिए घर की विजिट", "પ્રસૂતિ પછી માતાની સંભાળ માટે ઘરની મુલાકાત"),
    ("Newborn home-care follow-up (HBNC)", "नवजात की घर पर देखभाल का फॉलो-अप", "નવજાતની ઘરે સંભાળનું ફોલો-અપ"),
    ("Immunization session reminder and attendance support", "टीकाकरण सत्र की याद दिलाना और वहां पहुंचने में मदद करना", "રસીકરણ સત્રની યાદ અપાવવી અને ત્યાં પહોંચવામાં મદદ કરવી"),
    ("Young-child nutrition and Anganwadi growth-check follow-up", "छोटे बच्चे के पोषण और आंगनवाड़ी में उसकी बढ़त की जांच का फॉलो-अप", "નાના બાળકના પોષણ અને આંગણવાડીમાં તેની વૃદ્ધિની તપાસનું ફોલો-અપ"),
    ("Family-planning counselling appointment support", "परिवार नियोजन की सलाह के लिए अपॉइंटमेंट लेने में मदद करना", "કુટુંબ નિયોજનની સલાહ માટે મુલાકાતનો સમય લેવામાં મદદ કરવી"),
    ("TB treatment adherence and facility follow-up support", "टीबी की दवा नियमित लेने और स्वास्थ्य केंद्र के फॉलो-अप में मदद करना", "ટીબીની દવા નિયમિત લેવામાં અને આરોગ્ય કેન્દ્રના ફોલો-અપમાં મદદ કરવી"),
    ("NCD screening-clinic attendance and follow-up support", "गैर-संचारी रोगों की जांच के लिए क्लिनिक पहुंचने और फॉलो-अप में मदद करना", "બિનચેપી રોગોની તપાસ માટે ક્લિનિક પહોંચવામાં અને ફોલો-અપમાં મદદ કરવી"),
    ("Adolescent nutrition and health-session follow-up", "किशोरों के पोषण और स्वास्थ्य सत्र का फॉलो-अप", "કિશોરોના પોષણ અને આરોગ્ય સત્રનું ફોલો-અપ"),
    ("Household sanitation and safe-water follow-up", "घर की साफ-सफाई और सुरक्षित पीने के पानी का फॉलो-अप", "ઘરની સ્વચ્છતા અને સુરક્ષિત પીવાના પાણીનું ફોલો-અપ"),
    ("Referral appointment and transport-access follow-up", "रेफरल अपॉइंटमेंट और अस्पताल पहुंचने के लिए वाहन की व्यवस्था का फॉलो-अप", "રેફરલ મુલાકાત અને હોસ્પિટલ પહોંચવા વાહનની વ્યવસ્થાનું ફોલો-અપ"),
    ("Reported illness follow-up", "बताई गई बीमारी की स्थिति का फॉलो-अप", "જણાવેલી બીમારીની સ્થિતિનું ફોલો-અપ"),
    ("Worker reported no new concerns at this visit.", "इस विजिट में आशा कार्यकर्ता ने कोई नई परेशानी नहीं बताई।", "આ મુલાકાતમાં આશા કાર્યકરે કોઈ નવી ચિંતા જણાવી નથી."),
]
CATALOGUE = {text: dict(zip(("en-IN", "hi-IN", "gu-IN"), row)) for row in PHRASES for text in row}
COMMON_TERMS = {"bp", "anm", "anc", "asha", "hbnc", "hbyc", "tb", "ncd", "ors", "ifa", "phc", "chc", "opd", "kg", "mmhg", "hiv"}


def known_translation(text, language):
    return CATALOGUE.get(text, {}).get(language)


def needs_translation(text, language):
    if language == "en-IN":
        return bool(re.search(r"[\u0900-\u0963\u0970-\u097f\u0a80-\u0ae3]", text))
    # Danda punctuation and Indic digits are shared presentation characters;
    # their presence does not mean a Gujarati sentence is Hindi prose.
    foreign_script = r"[\u0a80-\u0ae3]" if language == "hi-IN" else r"[\u0900-\u0963\u0970-\u097f]"
    return bool(re.search(foreign_script, text) or any(
        word.casefold() not in COMMON_TERMS for word in re.findall(r"[A-Za-z]+", text)))
