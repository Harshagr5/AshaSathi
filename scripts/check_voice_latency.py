"""Measure a synthetic schedule turn through the local API with live providers."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers import SAMPLES
from app.service import collection_question


REPORTS = {
    'hi-IN': ('आज मीना के घर इक्कीस पर गई। उसकी माँ ने बताया कि बच्ची दूध नहीं पी रही है और हालत पहले से खराब है।',
              'हाँ, सही है। सेव कर दो।'),
    'gu-IN': ('આજે મીનાના ઘર નંબર એકવીસ પર મુલાકાત લીધી. તેની માતાએ જણાવ્યું કે બાળકી દૂધ પીતી નથી અને હાલત પહેલાં કરતાં ખરાબ છે.',
              'હા, સાચું છે. સાચવી દો.'),
    'en-IN': ('Today I visited Meena at house twenty one. Her mother said the child is not feeding and her condition is getting worse.',
              'Yes, please save this report.'),
}


def worker_post(client, settings, language):
    auth = client.post('/sessions', json=dict(worker_id='asha-01',
        pin=settings.worker_pin, language=language)).json()
    url = '/sessions/' + auth['session_id']
    headers = {'Authorization': 'Bearer ' + auth['token']}

    def post(route, **kwargs):
        response = client.post(url + route, headers=headers, **kwargs)
        if response.status_code != 200:
            raise ValueError(f"{route} HTTP {response.status_code}")
        return response
    return post


def check_report(client, settings, post, language):
    auth = client.post('/anm/sessions', json={'pin': settings.anm_pin}).json()
    for text, expected in zip(REPORTS[language], ('awaiting_confirmation', 'confirmed'), strict=True):
        audio = post('/speech', json={'text': text})
        start = perf_counter()
        result = post('/audio', files={'file': ('report.wav', audio.content, 'audio/wav')})
        body = result.json()
        if body.get('state') != expected or body.get('limited_mode'):
            raise ValueError(f"Expected {expected}, received {body.get('state')}")
        speech = post('/speech', json={'text': body['text']})
        print(language, expected, f"{(perf_counter()-start)*1000:.0f} ms",
              result.headers['Server-Timing'], speech.headers['Server-Timing'], flush=True)
        overview = client.get('/anm/' + auth['session_id'] + '/overview',
                              headers={'Authorization': 'Bearer ' + auth['token']}).json()
        flags = [f for f in overview['flags'] if f['patient_id'] == 'p-03']
        if expected == 'awaiting_confirmation':
            if body['proposed'].get('patient_id') != 'p-03' or flags:
                raise ValueError('Unexpected patient or premature review')
        elif not flags or not flags[0]['priority_reason']:
            raise ValueError('Missing review priority')
    print(language, 'confirmed review PASS', flush=True)


def check_schedule(post, language):
    audio = post('/speech', json={'text': SAMPLES[language]['schedule']})
    start = perf_counter()
    result = post('/audio', files={'file': ('sample.wav', audio.content, 'audio/wav')})
    body = result.json()
    if body.get('state') != 'answer' or [t['id'] for t in body.get('tasks', [])] != ['task-01']:
        raise ValueError(f"Unexpected schedule response ({body.get('state')})")
    speech = post('/speech', json={'text': body['text']})
    print(language, f"upload to reply audio {(perf_counter()-start)*1000:.0f} ms",
          result.headers['Server-Timing'], speech.headers['Server-Timing'],
          'limited' if body.get('limited_mode') else 'normal', flush=True)
    prompt = collection_question('blood_pressure', language)
    for expected in ('miss', 'hit'):
        response = post('/speech', json={'text': prompt})
        if response.headers['X-Prompt-Cache'] != expected:
            raise ValueError('Unexpected prompt cache status')
        print(language, expected, response.headers['Server-Timing'], flush=True)


def check(reports=False):
    failed = []
    for language in SAMPLES:
        with TemporaryDirectory() as tmp:
            settings = Settings(database=Path(tmp) / "voice.db", llm_mode="evon")
            if not settings.gnani_api_key:
                raise SystemExit("Set ASHA_GNANI_API_KEY before running the live check.")
            with TestClient(create_app(settings)) as client:
                post = worker_post(client, settings, language)
                try:
                    check_schedule(post, language)
                    if reports:
                        check_report(client, settings, post, language)
                except ValueError as exc:
                    print(language, exc, flush=True)
                    failed.append(language)
    if failed:
        raise SystemExit('Incomplete checks for ' + ', '.join(failed))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', action='store_true', help='Also test spoken reporting, approval and ANM priority.')
    check(parser.parse_args().reports)
