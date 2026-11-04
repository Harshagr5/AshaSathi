"""Short confirmation replies, kept outside the visit-extraction model.

Match the whole utterance: an affirmative prefix must never approve a correction
or a sentence containing negation. Repeated affirmatives are common on calls.
"""
import re
import unicodedata


def normalize_reply(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    characters = []
    for char in text:
        if char in "'’":
            continue
        category = unicodedata.category(char)
        if category == "Cf":
            continue
        characters.append(" " if category[0] in {"P", "S"} else char)
    return " ".join("".join(characters).split())


_AFFIRMATIVES = {
    # Hindi and common Roman spellings in speech transcripts.
    "सही", "सही है", "सही हैं", "ठीक", "ठीक है", "ठीक हैं", "हाँ", "हां",
    "जी हाँ", "जी हां", "जी सही है", "जी ठीक है", "बिल्कुल सही है",
    "सब सही है", "सब ठीक है", "सेव करो", "सेव कर दो", "सेव कर दें",
    "सेव कर दीजिए", "हाँ जी", "हां जी",
    "sahi", "sahi hai", "sahi he", "sahi h", "theek", "theek hai", "theek he",
    "thik", "thik hai", "thik he", "thik h", "haan", "han", "ha",
    "ji haan", "ji han", "ji sahi hai", "ji theek hai", "bilkul sahi hai",
    "save kar do", "save kardo",
    # English.
    "yes", "yeah", "yep", "correct", "thats correct", "that is correct",
    "right", "all correct", "everything is correct", "looks correct", "looks right",
    "okay", "ok", "all good", "confirm", "confirm it", "save", "save it",
    "save the record", "please save", "please save it", "confirm and save", "go ahead",
    # Gujarati.
    "હા", "હાં", "સાચું", "સાચુ", "સાચું છે", "સાચુ છે", "બરાબર", "બરાબર છે",
    "ઠીક", "ઠીક છે", "બધું સાચું છે", "બધું બરાબર છે", "જી હા", "હા જી",
    "પુષ્ટિ", "સેવ કરો", "સેવ કરી દો", "સાચવી લો", "સાચવી દો",
}
_CONFIRMATION = re.compile(
    r"(?:" + "|".join(re.escape(phrase) for phrase in sorted(_AFFIRMATIVES, key=len, reverse=True)) +
    r")(?:\s+(?:" + "|".join(re.escape(phrase) for phrase in sorted(_AFFIRMATIVES, key=len, reverse=True)) + r"))*"
)


def is_confirmation(text: str) -> bool:
    return _CONFIRMATION.fullmatch(normalize_reply(text)) is not None


def confirmation_needs_caution(text: str) -> bool:
    """Preserve the draft when approval also mentions corrections or negation."""
    value = normalize_reply(text)
    if len(value) > 250 or any(char.isdigit() for char in value):
        return True
    # Whitespace tokens preserve Indic combining marks; Python's \w boundary
    # would incorrectly match Gujarati "ન" inside a word such as "નોંધ".
    caution = set(('no not never dont without unless if but change wrong instead weight bp house patient '
        'वजन घर दूध दर्द मरीज तारीख વજન ઘર દૂધ દર્દી તારીખ '
        'नहीं नही मत गलत बदलो बदलना सुधार लेकिन अगर नको નહીં નથી ના ન ખોટું બદલો સુધારો પણ જો').split())
    return bool(caution.intersection(value.split()))


# Whole-turn commands: negated cancellations and corrections must not discard a draft.
_CANCELLATIONS = {
    "cancel", "cancel it", "cancel this", "cancel the draft", "cancel this draft",
    "cancel the report", "cancel this report", "discard it", "discard this draft",
    "discard the draft", "never mind", "nevermind", "please cancel", "please cancel it",
    "रद्द", "रद्द करो", "रद्द कर दो", "रद्द करदो", "रद्द कर दें", "रद्द कर दीजिए",
    "रद", "रद करो", "रद कर दो", "रद करदो", "रद्द करदो जी", "रद्द कर दो जी",
    "रिपोर्ट रद्द करो", "रिपोर्ट रद्द कर दो", "यह रिपोर्ट रद्द कर दो",
    "इसे रद्द कर दो", "इसको रद्द कर दो", "कैंसल", "कैंसल करो", "कैंसल कर दो",
    "कैंसिल", "कैंसिल करो", "कैंसिल कर दो",
    "radd", "radd karo", "radd kar do", "radd kardo", "rad", "rad karo",
    "rad kar do", "rad kardo", "radh", "radh karo", "radh kar do", "radh kardo",
    "રદ", "રદ કરો", "રદ કરી દો", "રદ કરશો", "આ રિપોર્ટ રદ કરો",
    "આ રિપોર્ટ રદ કરી દો", "કેન્સલ કરો", "કેન્સલ કરી દો",
}


def is_cancellation(text: str) -> bool:
    return normalize_reply(text) in _CANCELLATIONS


def cancellation_is_negated(text: str) -> bool:
    text = normalize_reply(text)
    return any(re.search(pattern, text) for pattern in (
        r"(?:रद्द|रद|कैंसल|कैंसिल)\s+(?:मत|नहीं|नही)",
        r"(?:मत|नहीं|नही)\s+(?:करो\s+)?(?:रद्द|रद|कैंसल|कैंसिल)",
        r"\b(?:dont|do not|never|not|no)\s+(?:please\s+)?(?:cancel|discard)\b",
        r"\b(?:radd|rad|radh|cancel)\s+(?:mat|nahi)\b",
        r"(?:રદ|કેન્સલ)\s+(?:ન|ના|નહીં)",
    ))
