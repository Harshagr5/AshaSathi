"""Generate synthetic spoken examples for the browser call simulator."""
import argparse
import asyncio
import io
from pathlib import Path
import wave

from app.config import Settings
from app.providers import Gnani, ProviderError


EXAMPLES = (
    ('hema-schedule', 'hi-IN', 'Vasudha', 'आज गर्भावस्था की विजिट के लिए मुझे किसके घर जाना है?'),
    ('hema-report', 'hi-IN', 'Vasudha', 'आज रीना के घर आठ पर विजिट की। बीपी एक सौ अठारह बटे अठहत्तर है। वजन उनसठ किलो है। परिवार ने कोई नई परेशानी नहीं बताई।'),
    ('hi-confirm', 'hi-IN', 'Vasudha', 'हाँ, सही है। सेव कर दो।'),
    ('rekha-schedule', 'gu-IN', 'Tarika', 'આજે ગર્ભાવસ્થાની તપાસ માટે કોના ઘરે જવાનું છે?'),
    ('rekha-report', 'gu-IN', 'Tarika', 'આજે કાવ્યાના ઘર નંબર પાંચ પર ગર્ભાવસ્થાની નિયમિત મુલાકાત લીધી. કોઈ નવી તકલીફ જણાવી નથી.'),
    ('gu-confirm', 'gu-IN', 'Tarika', 'હા, સાચું છે. સાચવી દો.'),
    ('madhuri-concern', 'hi-IN', 'Kalpana', 'आज आरुष के घर सात पर विजिट की। उसकी माँ ने बताया कि बच्चा दूध नहीं पी रहा और पहले से कम सक्रिय है।'),
    ('rekha-reply-1', 'gu-IN', 'Chetana', "3 નવેમ્બર 2026 ની મુલાકાતો: 1. કાવ્યા, ઘર 5, 3 નવેમ્બર 2026, ગર્ભાવસ્થાની તપાસના સમય અને પ્રસૂતિની તૈયારીનું ફોલો-અપ."),
    ('rekha-reply-2', 'gu-IN', 'Chetana', "કાવ્યા, ઘર 5. મુલાકાત 3 નવેમ્બર 2026. નિયમિત મુલાકાત નોંધાઈ. પરિવારે કોઈ નવી તકલીફ જણાવી નથી. સાચું હોય તો પુષ્ટિ કરો, અથવા સુધારો જણાવો."),
    ('madhuri-reply-1', 'hi-IN', 'Chetana', "आरुष, घर 7। विजिट 3 नवंबर 2026। उसकी माँ ने बताया कि बच्चा दूध नहीं पी रहा और पहले से कम सक्रिय है। ANM समीक्षा के लिए चिन्हित: दूध न पीना और कम सक्रियता। सही हो तो पुष्टि करें, या सुधार बताएं।"),
    ('hema-reply-1', 'hi-IN', 'Chetana', "3 नवंबर 2026 की विजिट: 1। रीना, घर 8, 3 नवंबर 2026, गर्भावस्था की जांच के अपॉइंटमेंट और प्रसव की तैयारी का फॉलो-अप।"),
    ('hema-reply-2', 'hi-IN', 'Chetana', "रीना, घर 8। विजिट 3 नवंबर 2026। परिवार ने कोई नई परेशानी नहीं बताई। BP: 118/78. वजन 59 किलो। जाँच के लिए माप दोहरा रही हूँ: BP: 118/78. वजन 59 किलो। सही हो तो पुष्टि करें, या सुधार बताएं।"),
)


async def generate(force=False):
    settings = Settings(tts_model='timbre-v3.0')
    if not settings.gnani_api_key:
        raise ValueError('Set ASHA_GNANI_API_KEY in .env before generating speech examples.')
    provider = Gnani(settings)
    output = Path(__file__).resolve().parents[1] / 'frontend/dist/assets/showcase-audio-v2'
    output.mkdir(parents=True, exist_ok=True)
    for name, language, voice, text in EXAMPLES:
        path = output / (name + '.wav')
        if path.exists() and not force:
            print('Already exists:', path.name)
            continue
        data = await provider.synthesize(text, language, voice=voice, sample_rate=48000)
        with wave.open(io.BytesIO(data), 'rb') as audio:
            seconds = audio.getnframes() / audio.getframerate()
            if not 0 < seconds <= 30:
                raise ValueError('Generated example exceeds the audio-turn duration limit.')
        path.write_bytes(data)
        print('Generated:', path.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--force', action='store_true', help='Regenerate existing example files.')
    arguments = parser.parse_args()
    try:
        asyncio.run(generate(arguments.force))
    except (ProviderError, ValueError, wave.Error):
        raise SystemExit('Audio generation failed. Check speech configuration, credits and output format.')
