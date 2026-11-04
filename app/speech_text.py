"""Spell measurement values for speech without changing stored/displayed numbers."""
import re

HI = ('शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस '
      'बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस '
      'चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ '
      'साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्नासी '
      'अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे').split()
EN = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
assert len(HI) == 100


def number_words(value, language):
    whole, dot, fraction = value.partition('.')
    n = int(whole)
    if not 0 <= n <= 999:
        return value
    def integer(num):
        if language == 'hi-IN':
            if num < 100:return HI[num]
            return HI[num//100]+' सौ'+(' '+HI[num%100] if num%100 else '')
        if num < 20:return EN[num]
        if num < 100:return TENS[num//10]+(' '+EN[num%10] if num%10 else '')
        return EN[num//100]+' hundred'+(' '+integer(num%100) if num%100 else '')
    words = integer(n)
    if dot:
        words += (' दशमलव ' if language == 'hi-IN' else ' point ')
        words += ' '.join((HI if language == 'hi-IN' else EN)[int(d)] for d in fraction)
    return words


def spoken_measurements(text, language):
    if language not in ('hi-IN','en-IN'):
        return text
    def bp(match):
        a,b=match.group(1,2)
        return ('बीपी ' if language == 'hi-IN' else 'blood pressure ')+number_words(a,language)+(' बटे ' if language == 'hi-IN' else ' over ')+number_words(b,language)
    text=re.sub(r'\bBP\s*:?\s*(\d{1,3})\s*/\s*(\d{1,3})(?!\d)',bp,text,flags=re.I)
    def weight(match):
        return ('वजन ' if language == 'hi-IN' else 'weight ')+number_words(match.group(1),language)+(' किलो' if language == 'hi-IN' else ' kilograms')
    return re.sub(r'(?:वजन|weight)\s+(\d{1,3}(?:\.\d+)?)\s*(?:किलो|kg\b|kilograms?\b)',weight,text,flags=re.I)
