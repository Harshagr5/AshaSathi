"""Human-readable dates for replies and speech; stored dates remain ISO."""
import re
from datetime import date


MONTHS = {
    "en-IN": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
    "hi-IN": ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"),
    "gu-IN": ("જાન્યુઆરી", "ફેબ્રુઆરી", "માર્ચ", "એપ્રિલ", "મે", "જૂન", "જુલાઈ", "ઑગસ્ટ", "સપ્ટેમ્બર", "ઑક્ટોબર", "નવેમ્બર", "ડિસેમ્બર"),
}

DATE_TOKEN = re.compile(r"(?<![\w/\-])(\d{4})([-/])(\d{2})\2(\d{2})(?![\w/\-])")


def spoken_date(value: date, language: str) -> str:
    return f"{value.day} {MONTHS[language][value.month - 1]} {value.year}"


def natural_dates(text: str, language: str) -> str:
    def replace(match):
        try:
            value = date(int(match[1]), int(match[3]), int(match[4]))
        except ValueError:
            return match[0]
        return spoken_date(value, language)

    return DATE_TOKEN.sub(replace, text)
