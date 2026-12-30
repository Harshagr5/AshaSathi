"""Verify guided Evon conversations against an isolated fictional database."""
import argparse
import asyncio
import tempfile
from datetime import timedelta
from pathlib import Path

import httpx

from app.config import Settings
from app.db import Store, encode, today
from app.providers import Evon, ProviderError
from app.service import Service


DIALOGUES = {
    'hi-IN': ['रीना घर 14 की गर्भावस्था की विजिट शुरू करें।',
              'परिवार ने कोई नई परेशानी नहीं बताई।', 'बीपी 118/78 है।', 'वजन 59 किलो है।'],
    'en-IN': ['Start a pregnancy visit for Reena at house 14.',
              'The family reports no new concerns.', 'BP is 118/78.', 'Weight is 59 kg.'],
    'gu-IN': ['ઘર 14ની રીનાની ગર્ભાવસ્થાની મુલાકાત શરૂ કરો.',
              'પરિવારે કોઈ નવી તકલીફ જણાવી નથી.', 'બીપી 118/78 છે.', 'વજન 59 કિલો છે.'],
}


class DiagnosticEvon(Evon):
    async def turn_decision(self, text, language, previous, focus):
        action = await super().turn_decision(text, language, previous, focus)
        print(language, 'Evon action', action, flush=True)
        return action

    async def plan(self, text, context, language, previous=None):
        plan = await super().plan(text, context, language, previous)
        print(language, 'Evon plan', plan.intent, flush=True)
        return plan


class DiagnosticService(Service):
    def validate_plan(self, plan, context, source, previous):
        try:
            super().validate_plan(plan, context, source, previous)
        except Exception as error:
            print("Validation:", getattr(error, "detail", type(error).__name__), flush=True)
            print("Synthetic plan:", plan.model_dump_json(exclude_none=True), flush=True)
            raise


PARAPHRASES = {
    'hi-IN': ('घरवालों के हिसाब से इस बार कोई नई दिक्कत नहीं है।',
              'रीना का प्रेशर {} को क्या लिखा था?', 'उस दिन कितने किलो थी वो?'),
    'gu-IN': ('ઘરનાં લોકોના કહેવા મુજબ કોઈ નવી તકલીફ નથી.',
              '{}ની મુલાકાતમાં રીનાનું બ્લડ પ્રેશર શું નોંધાયું હતું?', 'એ વખતે એનું વજન કેટલું નોંધ્યું હતું?'),
    'en-IN': ("According to her relatives, nothing new is bothering her.",
              "Could you pull up the pressure reading from Reena’s {} visit?", "How many kilos did she weigh then?"),
}


CONTROLS = {
    'hi-IN': ('अभी सेव मत करना, मुझे ज़रा सोचने दो।', 'हाँ, पर वजन गलत है, 60 किलो कर दो।',
              'अब सब सही है, इसे दर्ज कर दीजिए।', 'ये अधूरी रिपोर्ट हटा दो।'),
    'gu-IN': ('હમણાં સાચવતા નહીં, થોડી વાર થોભો.', 'હા પણ વજન સુધારીને 60 કિલો કરો.',
              'હવે બધું બરાબર છે, સાચવી લેજો.', 'આ અધૂરી નોંધ કાઢી નાખો.'),
    'en-IN': ('Please hold off on saving for a moment.', 'Yes, except she actually weighed 60 kilos.',
              'That looks right now, go ahead and file it.', 'Please throw away this unfinished draft.'),
    'mixed': ('Abhi save mat karna, થોડી વાર થોભો.', 'हाँ but વજન 60 kg कर दो।',
              'હવે બરાબર છે, save kar do.', 'આ draft cancel कर दो।'),
}


async def check(language, paraphrase=False, controls=None):
    settings = Settings(llm_mode='evon')
    if not settings.gnani_api_key:
        raise RuntimeError('Set ASHA_GNANI_API_KEY in .env.')
    with tempfile.TemporaryDirectory(prefix='ashasathi-evon-') as directory:
        store = Store(Path(directory) / 'check.sqlite3')
        auth = store.session('asha-01', language)
        session = store.authenticate(auth['session_id'], auth['token'])
        service = DiagnosticService(store, DiagnosticEvon(settings), 'evon')
        dialogue = list(DIALOGUES[language])
        if paraphrase:
            dialogue[1] = PARAPHRASES[language][0]
        for index, text in enumerate(dialogue):
            result = await service.turn(session, text)
            print(language, index + 1, result.get('state'), result.get('asked_field'), result.get('text'), flush=True)
            expected = 'awaiting_confirmation' if index == 3 else 'collecting'
            if result.get('state') != expected:
                raise RuntimeError(f'{language}: turn {index + 1} expected {expected}, got {result.get("state")}.')
            field = ('observations', 'blood_pressure', 'weight_kg', None)[index]
            if result.get('asked_field') != field:
                raise RuntimeError(f'{language}: turn {index + 1} expected {field}, got {result.get("asked_field")}.')
        visit = result['proposed']['visit']
        if (visit['bp_systolic'], visit['bp_diastolic'], visit['weight_kg']) != (118, 78, 59):
            raise RuntimeError(f'{language}: supplied measurements were not preserved.')
        confirmations = {'hi-IN': 'सही है', 'en-IN': 'confirm', 'gu-IN': 'હા'}
        approval = confirmations[language]
        if controls:
            hold, correction, approval, discard = CONTROLS[controls]
            paused = await service.turn(session, hold)
            pending = service.pending(session['id'])
            if (paused.get('state') != 'clarification' or not pending
                    or pending['id'] != result['draft_id'] or pending['revision'] != result['revision']):
                raise RuntimeError(f'{language}: hold did not preserve the draft.')
            edited = await service.turn(session, correction)
            print(language, 'correction', edited.get('state'), edited.get('text'), flush=True)
            updated = edited.get('proposed', {}).get('visit', {})
            if (edited.get('state') != 'awaiting_confirmation' or updated.get('weight_kg') != 60
                    or any(updated.get(k) != visit[k] for k in ('bp_systolic', 'bp_diastolic', 'observations'))):
                raise RuntimeError(f'{language}: correction must change only weight and require a new readback.')
        saved = await service.turn(session, approval)
        if saved.get('state') != 'confirmed':
            raise RuntimeError(f'{language}: spoken confirmation did not save the complete visit.')
        target = today() - timedelta(days=45)
        with store.connect() as db:
            for index in range(8):
                payload = {'visit_date': str(target + timedelta(days=index)), 'observations': 'Routine visit',
                           'bp_systolic': 115 + index, 'bp_diastolic': 75, 'weight_kg': 55 + index, 'flags': []}
                db.execute('INSERT INTO visits VALUES(?,?,?,?,?,?)',
                    (f'old-{index}', 'asha-01', 'p-01', encode(payload), 'Fictional old visit', index))
        queries = {
            'hi-IN': [f'रीना का {target} का बीपी बताओ।', 'और उसी दिन उसका वजन कितना था?'],
            'en-IN': [f"What was Reena's BP on {target}?", 'And her weight on that same day?'],
            'gu-IN': [f'{target}ના રોજ રીનાનું બીપી કેટલું હતું?', 'અને તે જ દિવસે તેમનું વજન કેટલું હતું?'],
        }
        if paraphrase:
            _, question, followup = PARAPHRASES[language]
            queries[language] = [question.format(target), followup]
        for text, expected_value in zip(queries[language], ('115/75', '55'), strict=True):
            answer = await service.turn(session, text)
            print(language, 'history', answer.get('state'), answer.get('text'), flush=True)
            if answer.get('state') != 'answer' or [v['id'] for v in answer.get('visits', [])] != ['old-0']:
                raise RuntimeError(f'{language}: dated history or its follow-up did not retrieve the requested old visit.')
            if expected_value not in answer['text']:
                raise RuntimeError(f'{language}: expected the historical measurement {expected_value}.')
            if service.pending(session['id']):
                raise RuntimeError(f'{language}: a lookup opened a new draft.')
        if controls:
            started = await service.turn(session, dialogue[0])
            if started.get('state') != 'collecting':
                raise RuntimeError(f'{language}: could not start a second visit for cancellation.')
            discarded = await service.turn(session, discard)
            if discarded.get('state') != 'cancelled' or service.pending(session['id']):
                raise RuntimeError(f'{language}: unfinished draft was not discarded.')
            print(f'PASS {controls}: hold, correction, separate approval and discard', flush=True)
        print(f'PASS {language}: guided collection, readback, save, old dated history, patient follow-up', flush=True)


async def main(languages, paraphrase=False, controls=False, mixed=False):
    for language in languages:
        await check(language, paraphrase, "mixed" if mixed else language if controls else None)
    print('READY: live Evon checks passed. Test records were isolated from the application database.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=list(DIALOGUES), default='hi-IN')
    parser.add_argument('--all', action='store_true', help='Check Hindi, English and Gujarati (uses API credits).')
    parser.add_argument('--paraphrase', action='store_true', help='Use alternate findings and history wording.')
    parser.add_argument('--controls', action='store_true', help='Check draft controls in the session language.')
    parser.add_argument('--mixed', action='store_true', help='Check draft controls with code switching.')
    args = parser.parse_args()
    try:
        asyncio.run(main(list(DIALOGUES) if args.all else [args.language], args.paraphrase, args.controls, args.mixed))
    except (ProviderError, RuntimeError) as exc:
        print('CHECK FAILED:', str(exc))
        raise SystemExit(1)
    except httpx.HTTPError as exc:
        print('CHECK FAILED: API/network request failed:', type(exc).__name__)
        raise SystemExit(1)
