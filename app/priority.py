"""Review ordering for confirmed reports. These cues are not clinical scores."""
import re

LABELS = {
    "worsening": "Worsening reported",
    "urgent_help": "Urgent help requested",
    "serious_symptom": "Serious concern reported",
}

# Also cover earlier records and planners that omitted the optional signal.
CUES = (
    ("worsening", r"\b(?:getting worse|worse than|worsening|deteriorating)\b|पहले से (?:और )?(?:खराब|बदतर)|हालत (?:बहुत खराब|बिगड़)|પહેલાં? (?:કરતાં|થી) ખરાબ|હાલત બગડી"),
    ("urgent_help", r"\b(?:needs? urgent help|help immediately|emergency help)\b|तुरंत मदद|तत्काल सहायता|તાત્કાલિક મદદ"),
    ("serious_symptom", r"\b(?:not feeding|stopped feeding|struggling to breathe|difficulty breathing|trouble breathing|unresponsive|unconscious|heavy bleeding)\b|दूध नहीं पी|सांस लेने में (?:दिक्कत|तकलीफ)|साँस लेने में (?:दिक्कत|तकलीफ)|बेहोश|बहुत खून बह|દૂધ (?:નથી પીત|પીત[ુંીો]+ નથી)|શ્વાસ લેવામાં તકલીફ|બેભાન"),
)
NEGATED = re.compile(r"\b(?:no|denies|denied|without|never|resolved|not)\b|नहीं|नही है|નથી|નહીં", re.I)


def priority_reason(quote, signal=None):
    for clause in re.split(r"[।.!?,;]|\bbut\b|लेकिन|પરંતુ", quote, flags=re.I):
        clause = " ".join(clause.split())
        for kind, pattern in CUES:
            match = re.search(pattern, clause, re.I)
            # 'not feeding' includes its own negative. Check the surrounding words.
            if match and not NEGATED.search(clause[:match.start()] + " " + clause[match.end():]):
                return LABELS[kind]
    if not NEGATED.search(quote):
        return LABELS.get(signal)
    return None
