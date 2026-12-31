import asyncio
import json
import re
import sqlite3
import time
import unicodedata
import uuid
from copy import deepcopy

from fastapi import HTTPException

from app.db import encode, today
from app.date_text import natural_dates
from app.dialogue import cancellation_is_negated, is_cancellation, is_confirmation, confirmation_needs_caution
from app.priority import priority_reason
from app.limited import LocalCommands
from app.providers import Evon, ProviderError
from app.models import Flag, HistoryQuery, Plan, Visit
from app.localization import known_translation, needs_translation


def norm(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def mask_mobile_numbers(text):
    """Remove common Indian mobile formats before model calls and transcript storage."""
    return re.sub(r"(?<!\d)(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)", "[mobile]", text)


def household_key(value):
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in norm(value))
    return text.lstrip("0") or "0"


def message(language, en, hi, gu):
    return {"en-IN": en, "hi-IN": hi, "gu-IN": gu}[language]


def english_name(patient):
    name = patient["name"]
    if needs_translation(name, "en-IN"):
        return next((alias for alias in patient["names"] if alias and alias.isascii()), name)
    return name


def without_redundant_readings(note, visit):
    """Speak structured measurements once per readback, retaining original evidence."""
    if visit.get("weight_kg") is not None:
        note = re.sub(r"(?:वजन|वज़न|વજન|weight)\s*(?:is\s+)?\d+(?:\.\d+)?\s*(?:kg\b|किलो|કિલો)(?:\s+(?:है|છે))?",
                      "", note, flags=re.I)
    if visit.get("bp_systolic") and visit.get("bp_diastolic"):
        note = re.sub(r"(?:bp|बीपी|બીપી|blood pressure)\s*:?\s*\d{2,3}\s*/\s*\d{2,3}(?:\s+(?:है|છે))?",
                      "", note, flags=re.I)
    return re.sub(r",\s*,", ",", note).strip(" ,")


def explicit_measurement_change(text):
    """Only intercept a single labelled replacement, leaving mixed replies to Evon."""
    phrase = norm(text).strip(" ।.!")
    weight = r"(?:व[जज़]+न|વજન|weight)"
    pressure = r"(?:bp|बीपी|બીપી|blood pressure)"
    correction = r"(?:गलत है|ખોટું છે|is wrong|wrong|सुधारें|સુધારો|correct)"
    prefix = rf"(?:{correction}[ ,।.]+)?"
    suffix = r"(?:\s+(?:है|છે|लिखो|લખો))?"
    for action, label, reading in (
        ("measure_weight", weight, r"\d{1,3}(?:\.\d+)?\s*(?:kg|किलो|કિલો)"),
        ("measure_bp", pressure, r"\d{2,3}\s*(?:/|over|बटा|પર)\s*\d{2,3}"),
    ):
        if re.fullmatch(rf"{prefix}{label}\s*(?:{correction}[ ,।.]+|is |હવે )?{reading}{suffix}", phrase):
            return action
    return None


def guided_update(action, text, previous, patients):
    """Apply a single, unambiguous answer to the active visit in spoken order."""
    if not previous or previous["plan"]["intent"] != "report":
        return None
    current = previous["plan"]
    if any(p["id"] != current.get("patient_id") and
           any(norm(name) in norm(text) for name in p["names"] if name)
           for p in patients):
        return None
    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    if previous["stage"] == "awaiting_confirmation" and action in ("measure_weight", "measure_bp"):
        visit = current["visit"]
        old = ([visit.get("weight_kg")] if action == "measure_weight"
               else [visit.get("bp_systolic"), visit.get("bp_diastolic")])
        if len(numbers) == 2 * len(old):
            halves = [list(map(float, numbers[:len(old)])), list(map(float, numbers[len(old):]))]
            if halves.count(old) != 1:
                raise HTTPException(422, "Please repeat the measurement clearly.")
            # Leave the direction of a correction to semantic extraction.
            return None
        if len(numbers) != len(old):
            return None
    if action == "finding" and previous["asked_field"] == "observations" and not numbers:
        if len(text) > 2000 or "?" in text:
            return None
        changes = {"observations": text.strip()}
    elif action == "measure_bp" and len(numbers) == 2 and all(n.isdecimal() and len(n) <= 3 for n in numbers):
        changes = {"bp_systolic": int(numbers[0]), "bp_diastolic": int(numbers[1])}
    elif action == "measure_weight" and len(numbers) == 1:
        changes = {"weight_kg": float(numbers[0])}
    else:
        return None
    try:
        return Plan.model_validate({**current, "visit": {**current["visit"], **changes}})
    except ValueError as error:
        raise HTTPException(422, "Please repeat the measurement clearly.") from error


def reversed_bp(visit):
    return (visit.bp_systolic is not None and visit.bp_diastolic is not None
            and visit.bp_systolic <= visit.bp_diastolic)


def missing_visit_fields(plan):
    if plan.intent != "report":
        return []
    visit = plan.visit
    if visit is None:
        return ["observations"]
    missing = [] if visit.observations.strip() else ["observations"]
    if visit.visit_type == "anc":
        if "blood_pressure" not in visit.not_measured:
            if visit.bp_systolic is None and visit.bp_diastolic is None:
                missing.append("blood_pressure")
            elif visit.bp_systolic is None:
                missing.append("bp_systolic")
            elif visit.bp_diastolic is None:
                missing.append("bp_diastolic")
        if visit.weight_kg is None and "weight_kg" not in visit.not_measured:
            missing.append("weight_kg")
    return missing


def collection_question(field, language):
    questions = {
        "observations": ("What did you observe or what did the family report at this visit?",
            "इस विजिट में क्या देखा या परिवार ने क्या बताया?", "આ મુલાકાતમાં શું જોયું અથવા પરિવારે શું જણાવ્યું?"),
        "blood_pressure": ("What was the blood pressure? You can say it was not measured.",
            "बीपी कितना था? माप नहीं लिया हो तो बता दें।", "બીપી કેટલું હતું? માપ્યું ન હોય તો જણાવો."),
        "repeat_bp": ("Please repeat both BP numbers, upper first and then lower.",
            "बीपी के दोनों माप फिर से बताएं, पहले ऊपर वाला फिर नीचे वाला।",
            "બીપીના બંને આંકડા ફરી જણાવો, પહેલાં ઉપરનો અને પછી નીચેનો."),
        "bp_systolic": ("What was the upper blood pressure reading?", "बीपी का ऊपर वाला माप कितना था?", "બીપીનો ઉપરનો આંક કેટલો હતો?"),
        "bp_diastolic": ("What was the lower blood pressure reading?", "बीपी का नीचे वाला माप कितना था?", "બીપીનો નીચેનો આંક કેટલો હતો?"),
        "weight_kg": ("What was the weight in kilograms? You can say it was not measured.",
            "वजन कितने किलो था? माप नहीं लिया हो तो बता दें।", "વજન કેટલા કિલો હતું? માપ્યું ન હોય તો જણાવો."),
    }
    return message(language, *questions[field])


class Service:
    def __init__(self, store, planner, mode):
        self.store, self.planner, self.mode = store, planner, mode

    async def localize_values(self, texts, language):
        values = [known_translation(text, language) or text for text in texts]
        cached = {row['source']: row['text'] for row in self.store.rows(
            'SELECT source,text FROM localized_text WHERE language=?', (language,))}
        values = [cached.get(value, value) if needs_translation(value, language) else value for value in values]
        indices = [i for i, value in enumerate(values) if needs_translation(value, language)]
        if indices and hasattr(self.planner, "localize"):
            originals = list(dict.fromkeys(values[i] for i in indices))
            mapping = {}
            for offset in range(0, len(originals), 4):
                chunk = originals[offset:offset + 4]
                try:
                    translated = await self.planner.localize(chunk, language)
                except ProviderError:
                    # Keep the original wording available. Never cache failed translations.
                    mapping.update((original, original) for original in chunk)
                    continue
                mapping.update(zip(chunk, translated))
                with self.store.connect() as db:
                    db.executemany('INSERT OR REPLACE INTO localized_text(source,language,text) VALUES(?,?,?)',
                                   [(original, language, result) for original, result in zip(chunk, translated)])
            for i in indices:
                values[i] = mapping[values[i]]
        return values

    async def localized_visit(self, visit, language):
        view = deepcopy(visit)
        fields = [(view, "observations"), (view, "next_visit_reason")]
        fields += [(flag, "reason") for flag in view.get("flags", [])]
        fields = [(item, key) for item, key in fields if item.get(key)]
        values = await self.localize_values([item[key] for item, key in fields], language)
        for (item, key), value in zip(fields, values):
            item[key] = value
        return view

    async def localized_records(self, records, language):
        """A worker's language view, without changing source records or quotes."""
        view = deepcopy(records)
        fields = [(task, "reason") for task in view.get("tasks", [])]
        for visit in view.get("visits", []):
            payload = visit["payload"]
            fields += [(payload, "observations"), (payload, "next_visit_reason")]
            fields += [(flag, "reason") for flag in payload.get("flags", [])]
        for flag in view.get("flags", []):
            if flag.get('review_note'):
                flag['review_note'] = re.sub(r'^Synthetic demo:\s*', '', flag['review_note'], flags=re.I)
            fields += [(flag, "reason"), (flag, "review_note")]
        fields = [(item, key) for item, key in fields if item.get(key)]
        values = await self.localize_values([item[key] for item, key in fields], language)
        for (item, key), value in zip(fields, values):
            item[key] = value
        return view

    def reply(self, session, text, **kwargs):
        return {"text": natural_dates(text, session["language"]), "language": session["language"], "llm_mode": self.mode,
                "synthetic_data": True, **kwargs}

    def speech_retry(self, session, truncated=False):
        text = message(session['language'],
            'The recording was incomplete. Please repeat it in a shorter message.' if truncated else 'I could not hear clear speech. Please say that again.',
            'रिकॉर्डिंग पूरी नहीं मिली। कृपया छोटी बात में दोबारा बताएं।' if truncated else 'आवाज़ साफ़ नहीं सुनाई दी। कृपया दोबारा बोलें।',
            'રેકોર્ડિંગ પૂરું મળ્યું નથી. કૃપા કરીને ટૂંકા સંદેશમાં ફરી જણાવો.' if truncated else 'અવાજ સ્પષ્ટ સંભળાયો નથી. કૃપા કરીને ફરી બોલો.')
        # Nothing incomplete or empty enters the planner, confirmation handling,
        # transcript history or pending draft. A hands-free caller can retry.
        return self.reply(session, text, state='clarification', speech_issue='truncated' if truncated else 'no_speech')

    def pending(self, sid):
        rows = self.store.rows("""SELECT d.*, q.prompt, COALESCE(q.asked_concern,0) AS asked_concern
            FROM drafts d LEFT JOIN draft_dialogue q ON q.draft_id=d.id
            WHERE d.session_id=? AND d.state='pending'""", (sid,))
        return rows[0] if rows else None

    def cancel(self, session, pending=None):
        with self.store.connect() as db:
            sql = "UPDATE drafts SET state='cancelled' WHERE session_id=? AND state='pending'"
            params = (session["id"],)
            if pending:
                sql += " AND id=? AND revision=?"
                params += (pending["id"], pending["revision"])
            count = db.execute(sql, params).rowcount
            if pending and not count:
                raise HTTPException(409, "The draft changed. Please review it again.")
        self.store.set_focus(session["id"], None)
        return self.reply(session, message(session["language"],
            "Draft cancelled. No visit was saved." if count else "There is no draft to cancel.",
            "ड्राफ्ट रद्द किया। कोई विजिट सेव नहीं हुई।" if count else "रद्द करने के लिए कोई ड्राफ्ट नहीं है।",
            "ડ્રાફ્ટ રદ કર્યો. કોઈ મુલાકાત સાચવી નથી." if count else "રદ કરવા માટે કોઈ ડ્રાફ્ટ નથી."), state="cancelled")

    def validate_plan(self, plan, context, source, previous):
        patients = {p["id"]: p for p in context["patients"]}
        if plan.new_patient:
            if plan.intent != "report" or plan.patient_id:
                raise HTTPException(422, "Please clarify whether this is a new patient or an existing patient.")
            person = plan.new_patient
            if norm(person.name) not in norm(source):
                raise HTTPException(422, "Please repeat the new patient's name clearly.")
            key = household_key(person.household)
            source_houses = {household_key(part) for part in re.findall(r"[\w/-]+", source)}
            if key not in source_houses:
                raise HTTPException(422, "Please repeat the household number clearly.")
        if plan.patient_id:
            if plan.patient_id not in patients:
                raise HTTPException(403, "That patient is not assigned to this worker.")
            patient = patients[plan.patient_id]
            houses = re.findall(r"(?:\bhouse(?:hold)?|घर|ઘર)\s*(?:number|no\.?|नंबर|नम्बर|નંબર)?\s*(\d+)(?![\w/-])", source, re.I)
            if houses and household_key(houses[-1]) != household_key(patient["household"]):
                raise HTTPException(422, "Please identify the patient by name and household.")
            # A correction can inherit the previously resolved patient. Otherwise a
            # roster name/identifier must actually be present in the caller's words.
            inherited = previous and previous["plan"].get("patient_id") == plan.patient_id
            focus_id = context.get("focus", {}).get("patient_id")
            other_mentions = [p for p in patients.values() if p["id"] != plan.patient_id and
                              any(norm(x) in norm(source) for x in [p["id"], p["name"], *p["names"]])]
            inherited = inherited or (focus_id == plan.patient_id and not other_mentions)
            if not inherited and not any(norm(x) in norm(source) for x in [patient["id"], patient["name"], *patient["names"]]):
                raise HTTPException(422, "Please identify the patient by name and household.")
            matching = [p for p in patients.values() if any(norm(x) in norm(source) for x in p["names"])]
            if len(matching) > 1:
                house_matches = [p for p in matching if re.search(r"(?<!\d)" + re.escape(p["household"]) + r"(?!\d)", source)]
                if len(house_matches) != 1 or house_matches[0]["id"] != plan.patient_id:
                    raise HTTPException(422, "More than one patient matches. Please say the household number.")
        if plan.intent in ("report", "history") and not plan.patient_id and not (plan.intent == "report" and plan.new_patient):
            raise HTTPException(422, "Please identify the patient by name and household.")
        if plan.intent == "report":
            if plan.visit is None:
                raise HTTPException(422, "Please provide the visit details.")
            visit = plan.visit
            if visit.visit_date > today():
                raise HTTPException(422, "A completed visit cannot have a future date.")
            if visit.next_visit_date and visit.next_visit_date < visit.visit_date:
                raise HTTPException(422, "Follow-up date is before the visit. Please clarify.")
            # Gnani's transcribe mode normalizes spoken numbers. Reject ungrounded
            # numerical extraction rather than silently inserting invented values.
            numeric_source = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in source)
            spoken_numbers = {float(x) for x in re.findall(r"(?<![\d.])\d+(?:\.\d+)?", numeric_source)}
            for field in ("bp_systolic", "bp_diastolic", "weight_kg", "gestational_weeks", "hemoglobin_g_dl"):
                value = getattr(visit, field)
                if value is not None and float(value) not in spoken_numbers:
                    raise HTTPException(422, f"Please repeat {field} clearly. Its value was not found in the transcript.")
            if visit.not_measured and not any(word in norm(source) for word in (
                "no measurements", "didn't measure", "did not measure", "not measured", "not taken", "unavailable", "unknown", "don't know", "not available",
                "नहीं", "नही", "पता नहीं", "मालूम नहीं", "નથી", "નહીં", "ખબર નથી")):
                raise HTTPException(422, "Please clarify which measurement was not taken.")
            if visit.bp_systolic is not None or visit.bp_diastolic is not None:
                visit.not_measured = [field for field in visit.not_measured if field != "blood_pressure"]
            visit.not_measured = [field for field in visit.not_measured if getattr(visit, field, None) is None]
            # Recover an omitted warning only from verbatim current observations.
            for excerpt in re.split(r"[।.!?\n]", visit.observations):
                excerpt = excerpt.strip()
                if (len(visit.flags) < 8 and 2 <= len(excerpt) <= 400 and excerpt in source
                        and priority_reason(excerpt)
                        and not any(priority_reason(f.evidence_quote, f.signal) for f in visit.flags)):
                    visit.flags.append(Flag(reason=excerpt[:300], evidence_quote=excerpt))
            for flag in visit.flags:
                if norm(flag.evidence_quote) not in norm(source):
                    raise HTTPException(422, "A concern lacked supporting words in the transcript. Please clarify.")
        if plan.intent in ("complete_task", "reschedule"):
            task = next((t for t in context["tasks"] if t["id"] == plan.task_id), None)
            if not task:
                raise HTTPException(403, "That task is not assigned to this worker.")
            if task["status"] != "pending":
                raise HTTPException(409, "This task is already complete.")
            if plan.intent == "reschedule" and not plan.target_date:
                raise HTTPException(422, "Please specify the new visit date.")
            if plan.intent == "reschedule" and plan.target_date < today():
                raise HTTPException(422, "Please choose today or a future date.")

    async def turn(self, session, text):
        text = mask_mobile_numbers(text)
        try:
            pending = self.pending(session["id"])
            try:
                result = await self._turn(session, text)
            except ProviderError:
                local = Service(self.store, LocalCommands(), "local")
                if (pending != self.pending(session["id"]) or
                        (is_confirmation(text) and confirmation_needs_caution(text))):
                    result = local.retry_later(session)
                else:
                    result = await local._turn(session, text)
                result["limited_mode"] = True
        except HTTPException as error:
            pending_conflict = error.status_code == 409 and str(error.detail).startswith("Confirm or cancel the current draft")
            if error.status_code != 422 and not pending_conflict:
                raise
            questions = {
                "Please identify the patient by name and household.": ("Please say the person's name and household. New patients can also be added after confirmation.", "नाम और घर नंबर बताएं। नया मरीज भी पुष्टि के बाद जोड़ा जा सकता है।", "નામ અને ઘર નંબર જણાવો. નવા દર્દીને પણ પુષ્ટિ પછી ઉમેરી શકાય છે."),
                "Please repeat the new patient's name clearly.": ("Please repeat the new person's name clearly.", "कृपया नए मरीज का नाम साफ़-साफ़ दोहराएं।", "કૃપા કરીને નવા દર્દીનું નામ સ્પષ્ટ રીતે ફરી કહો."),
                "Please repeat the household number clearly.": ("What is the household number?", "घर का नंबर क्या है?", "ઘરનો નંબર શું છે?"),
                "Please clarify which measurement was not taken.": ("Which measurement was not taken?", "कौन सा माप नहीं लिया गया?", "કયું માપ લેવામાં આવ્યું નથી?"),
                "The history start date is after the end date. Please clarify.": ("What start and end dates should I search?", "किस तारीख से किस तारीख तक की विजिट देखनी है?", "કઈ તારીખથી કઈ તારીખ સુધીની મુલાકાતો જોવી છે?"),
                "Please identify which earlier history request to continue.": ("Whose history and which dates should I search?", "किस मरीज की और किन तारीखों की विजिट देखनी है?", "કયા દર્દીની અને કઈ તારીખોની મુલાકાતો જોવી છે?"),
                "Confirm or cancel the current draft before starting a different update.": ("Please confirm or cancel the current report before starting another person's report.", "पहले मौजूदा रिपोर्ट की पुष्टि करें या रद्द करें, फिर दूसरे मरीज की रिपोर्ट बताएं।", "પહેલાં હાલના અહેવાલની પુષ્ટિ કરો અથવા રદ કરો, પછી બીજા દર્દીનો અહેવાલ આપો."),
            }
            question = questions.get(str(error.detail), (str(error.detail), "यह जानकारी स्पष्ट नहीं हुई। कृपया नाम, घर नंबर और बदली हुई जानकारी साफ़-साफ़ दोहराएं।", "વિગતો સ્પષ્ટ થઈ નથી. કૃપા કરીને નામ, ઘર નંબર અને સુધારો ફરી જણાવો."))
            result = self.reply(session, message(session["language"], *question), state="clarification")
        self.store.record_exchange(session["id"], text, result)
        return result

    def retry_later(self, session):
        return self.reply(session, message(session["language"],
            "Limited mode. I couldn't process that. Nothing changed. Try again or ask for today's visits.",
            "अभी सीमित सेवा है। कोई बदलाव नहीं हुआ। फिर कोशिश करें या आज की विजिट पूछें।",
            "હાલ સેવા મર્યાદિત છે. કોઈ ફેરફાર થયો નથી. ફરી પ્રયાસ કરો અથવા આજની મુલાકાતો પૂછો."),
            state="unavailable")

    async def _turn(self, session, text):
        language, sid = session["language"], session["id"]
        pending = self.pending(sid)
        semantic = hasattr(self.planner, "turn_decision")
        if pending and ("?" in text or "？" in text) and (is_confirmation(text) or is_cancellation(text)):
            return self.reply(session, message(language, "Nothing changed. Please repeat your decision.",
                "कुछ नहीं बदला। अपना फैसला फिर से बताएं।", "કંઈ બદલાયું નથી. ફરી તમારો નિર્ણય જણાવો."), state="clarification")
        if not semantic and is_confirmation(text):
            if pending:
                if pending["stage"] == "collecting":
                    return self.reply(session, pending.get("prompt") or collection_question(pending["asked_field"], language),
                        state="collecting", draft_id=pending["id"], revision=pending["revision"],
                        proposed=json.loads(pending["payload"]), asked_field=pending["asked_field"])
                return self.confirm(session, pending["id"], pending["revision"])
            return self.reply(session, message(language, "There is no draft to confirm.", "पुष्टि के लिए कोई ड्राफ्ट नहीं है।", "પુષ્ટિ કરવા માટે કોઈ ડ્રાફ્ટ નથી."))
        if not semantic and is_cancellation(text):
            return self.cancel(session)
        context = self.store.context(session["worker_id"])
        context["conversation"] = self.store.conversation(sid)
        context["focus"] = self.store.focus(sid)
        # A schedule or lookup can establish pronoun context. Never carry that
        # patient or their history filters into an explicitly different case.
        focused = context["focus"].get("patient_id")
        if focused and not pending:
            utterance = norm(text)
            if any(p["id"] != focused and any(name and norm(name) in utterance
                   for name in [p["id"], p["name"], *p["names"]]) for p in context["patients"]):
                context["focus"] = {"patient_id": None, "history_query": None}
                self.store.set_focus(sid, None)
        previous = {"plan": json.loads(pending["payload"]), "transcript": pending["transcript"],
                    "stage": pending["stage"], "asked_field": pending["asked_field"], "prompt": pending.get("prompt")} if pending else None
        action = "other"
        plan = None
        # Exact schedule requests and answers to a single pending measurement
        # can follow the same validation path without a remote classification.
        if isinstance(self.planner, Evon) and (not pending or pending["stage"] == "collecting"):
            plan = await LocalCommands().plan(text, context, language, previous)
        if semantic and plan is None:
            if isinstance(self.planner, Evon) and pending and pending["stage"] == "awaiting_confirmation" and previous["plan"]["intent"] == "report":
                action = explicit_measurement_change(text)
            if not action or action == "other":
                action = await self.planner.turn_decision(text, language, previous, context["focus"])
            if pending and action == "confirm" and pending["stage"] == "awaiting_confirmation" and not confirmation_needs_caution(text):
                return self.confirm(session, pending["id"], pending["revision"])
            if pending and action == "discard" and not cancellation_is_negated(text):
                return self.cancel(session, pending)
            if action in ("hold", "confirm", "discard") or (pending and action == "other"):
                if pending and pending["stage"] == "collecting":
                    return self.reply(session, pending.get("prompt") or collection_question(pending["asked_field"], language),
                        state="collecting", draft_id=pending["id"], revision=pending["revision"],
                        proposed=previous["plan"], asked_field=pending["asked_field"])
                return self.reply(session, message(language,
                    "Please clarify whether to save, correct or discard the draft.",
                    "बताएं, ड्राफ्ट सेव करना है, सुधारना है या रद्द करना है?",
                    "ડ્રાફ્ટ સાચવવો છે, સુધારવો છે કે રદ કરવો છે?"), state="clarification")
        if not semantic and pending and pending["stage"] == "awaiting_confirmation" and not confirmation_needs_caution(text) and hasattr(self.planner, 'confirms_draft'):
            if await self.planner.confirms_draft(text, language, previous):
                return self.confirm(session, pending['id'], pending['revision'])
        reading = action in ("history", "blood_pressure", "weight_kg", "gestational_weeks", "hemoglobin_g_dl")
        if action == "schedule" and not any(
            norm(name) in norm(text) for patient in context["patients"] for name in patient["names"] if name
        ):
            plan = await self.planner.schedule_plan(text, language)
        elif reading and action != "history":
            plan = self.planner.focused_lookup(text, context, action)
        elif action in ("finding", "measure_bp", "measure_weight"):
            plan = guided_update(action, text, previous, context["patients"])
        if plan is None:
            plan = await self.planner.plan(text, context, language, previous)
            if plan is None and isinstance(self.planner, LocalCommands):
                return self.retry_later(session)
        if ((reading and plan.intent != "history") or (semantic and plan.intent == "cancel")
                or (action == "request" and plan.intent not in ("history", "schedule", "clarify"))):
            return self.reply(session, message(language,
                "Please repeat the patient name and request.", "मरीज़ का नाम और अनुरोध फिर से बताएं।",
                "દર્દીનું નામ અને વિનંતી ફરીથી જણાવો."), state="clarification")
        if plan.intent == "cancel":
            if cancellation_is_negated(text):
                return self.reply(session, message(language,
                    "The draft is unchanged. Confirm to save, or tell me a correction.",
                    "ड्राफ्ट बदला नहीं है। सेव करने के लिए पुष्टि करें, या सुधार बताएं।",
                    "ડ્રાફ્ટ બદલ્યો નથી. સાચવવા માટે પુષ્ટિ કરો અથવા સુધારો જણાવો."), state="clarification")
            return self.cancel(session)
        source = pending["transcript"] + "\nCorrection: " + text if pending else text
        if not pending:
            # Carry only unfinished clarification exchanges, never a confirmed visit's measurements.
            carried = []
            history = context["conversation"]
            index = len(history) - 1
            while index > 0 and history[index]["role"] == "assistant" and history[index].get("state") == "clarification" and len(carried) < 4:
                if history[index-1]["role"] != "user":
                    break
                carried.insert(0, history[index-1]["text"])
                index -= 2
            source = "\n".join([*carried, text])
        if plan.intent == "report" and plan.visit is None:
            plan.visit = Visit()
        if previous and plan.intent == "report" and previous["plan"]["intent"] == "report":
            same_patient = plan.patient_id and plan.patient_id == previous["plan"].get("patient_id")
            old_person = previous["plan"].get("new_patient")
            same_new_person = plan.new_patient and old_person and norm(plan.new_patient.name) == norm(old_person["name"])
            if same_patient or same_new_person:
                visit_fields = plan.visit.model_dump(exclude_unset=True)
                old_visit = previous["plan"]["visit"]
                if previous["stage"] == "awaiting_confirmation" and action in ("measure_weight", "measure_bp"):
                    fields = ("weight_kg",) if action == "measure_weight" else ("bp_systolic", "bp_diastolic")
                    values = [visit_fields.get(field) for field in fields]
                    if None in values or values == [old_visit.get(field) for field in fields]:
                        raise HTTPException(422, "Please repeat the measurement clearly.")
                    visit_fields = {field: visit_fields[field] for field in fields}
                if previous["stage"] == "collecting":
                    # A model may mark both measurements unavailable despite a
                    # spoken weight. Preserve the complete reply for readback.
                    weights = re.findall(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*(?:kg\b|किलो|કિલો)", text, re.I)
                    if (len(weights) == 1 and "weight_kg" in visit_fields.get("not_measured", [])
                            and not old_visit.get("weight_kg") and not visit_fields.get("weight_kg")):
                        # Recover only a direct, unambiguous weight statement paired
                        # with a separate explicit statement that BP was not taken.
                        measurement = re.search(
                            r"(?:वजन|वज़न|વજન|weight)\s*(?:is\s+)?\d+(?:\.\d+)?\s*(?:kg\b|किलो|કિલો)"
                            r"\s*(?:है|છે)?[.,।\s]+(?:bp|बीपी|બીપી|blood pressure)\s*"
                            r"(?:नहीं मापा|मापा नहीं|માપ્યું નથી|નથી માપ્યું|(?:was )?not (?:taken|measured))[.।\s]*$",
                            text, re.I)
                        if not measurement or not 0 < float(weights[0]) <= 500:
                            raise HTTPException(422, "Please clarify which measurement was not taken.")
                        visit_fields["weight_kg"] = float(weights[0])
                        visit_fields["not_measured"] = ["blood_pressure"]
                        extra = text[:measurement.start()].strip(" ,।.")
                        if extra and extra not in visit_fields.get("observations", ""):
                            visit_fields["observations"] = old_visit["observations"] + " " + extra
                    # An answer about a new problem should not erase earlier readings.
                    for key in ("bp_systolic", "bp_diastolic", "weight_kg", "gestational_weeks", "hemoglobin_g_dl"):
                        if visit_fields.get(key) is None and old_visit.get(key) is not None:
                            visit_fields.pop(key, None)
                    if not visit_fields.get("observations"):
                        visit_fields.pop("observations", None)
                    if not visit_fields.get("flags"):
                        visit_fields.pop("flags", None)
                    if old_visit.get("visit_type") == "anc" and visit_fields.get("visit_type") == "other":
                        visit_fields.pop("visit_type")
                    visit_fields["not_measured"] = sorted(set(old_visit.get("not_measured", []))
                                                            | set(visit_fields.get("not_measured", [])))
                plan.visit = Visit.model_validate({**old_visit, **visit_fields})
                if (action == "update" and previous["stage"] == "awaiting_confirmation"
                        and plan.model_dump(mode="json") == previous["plan"]):
                    return self.reply(session, message(language,
                        "I missed the correction. Which detail should change, and what is the new value?",
                        "सुधार समझ नहीं आया। क्या बदलना है और सही जानकारी क्या है?",
                        "સુધારો સમજાયો નથી. શું બદલવાનું છે અને સાચી માહિતી શું છે?"),
                        state="clarification")
        if plan.intent == "report" and plan.visit.visit_type == "other" and not plan.visit.observations:
            patient = next((p for p in context["patients"] if p["id"] == plan.patient_id), None)
            if patient and patient["category"] == "pregnancy":
                plan.visit.visit_type = "anc"
        if plan.intent == "report":
            pairs = re.findall(r"(?<!\d)(\d{2,3})\s*/\s*(\d{2,3})(?!\d)", text)
            if len(pairs) == 1:
                first, second = map(int, pairs[0])
                if (first <= second and plan.visit.bp_systolic == second
                        and plan.visit.bp_diastolic == first):
                    # A model may silently reorder a dictated pair. Ask for a repeat instead.
                    plan.visit.bp_systolic, plan.visit.bp_diastolic = first, second
        if plan.intent == "history":
            self.validate_plan(plan, context, text, None)
        else:
            self.validate_plan(plan, context, source, previous)
        if plan.intent == "clarify":
            question = plan.clarification or message(language, "Please clarify.", "कृपया स्पष्ट करें।", "કૃપા કરીને સ્પષ્ટ કરો.")
            question, = await self.localize_values([question], language)
            return self.reply(session, question, state="clarification")
        if plan.intent in ("report", "complete_task", "reschedule"):
            previous_new = previous and previous["plan"].get("new_patient")
            if previous_new and plan.new_patient and norm(previous_new["name"]) != norm(plan.new_patient.name):
                correction = any(word in norm(text) for word in ("नहीं", "नही", "गलत", "सुधार", "बदल", "correction", "change", "instead", "wrong", "actually", " not ", "નથી", "સુધારો", "બદલો"))
                if not correction:
                    raise HTTPException(409, "Confirm or cancel the current draft before starting a different update.")
            # Do not overwrite a visit draft with a different patient or operation.
            if previous and (previous["plan"]["intent"] != plan.intent or previous["plan"].get("patient_id") != plan.patient_id
                             or previous["plan"].get("task_id") != plan.task_id):
                raise HTTPException(409, "Confirm or cancel the current draft before starting a different update.")
            return await self.save_draft(session, plan, source, pending)
        if plan.intent == "schedule":
            date = plan.target_date or today()
            tasks = [t for t in context["tasks"] if t["status"] == "pending" and
                     (t["due_date"] < str(today()) if plan.overdue else t["due_date"] == str(date))
                     and (not plan.work_type or t.get("work_type", "other") == plan.work_type)]
            tasks.sort(key=lambda t: (t["due_date"], t["id"]))
            patients = {p["id"]: p for p in context["patients"]}
            title = message(language, f"Overdue visits: {len(tasks)}." if plan.overdue else f"Visits on {date}: {len(tasks)}.",
                            f"बाकी रह गई विजिट: {len(tasks)}।" if plan.overdue else f"{date} की विजिट: {len(tasks)}।",
                            f"બાકી મુલાકાતો: {len(tasks)}." if plan.overdue else f"{date} ની મુલાકાતો: {len(tasks)}.")
            reasons = await self.localize_values([t['reason'] for t in tasks], language)
            for task, reason in zip(tasks, reasons):
                p = patients[task["patient_id"]]
                title += message(language, f" {english_name(p)}, house {p['household']}, {task['due_date']}, {reason}.",
                    f" {p['names'][1]}, घर {p['household']}, {task['due_date']}, {reason}।",
                    f" {p['names'][2]}, ઘર {p['household']}, {task['due_date']}, {reason}.")
            patient_ids = {task["patient_id"] for task in tasks}
            self.store.set_focus(sid, next(iter(patient_ids)) if len(patient_ids) == 1 else None)
            return self.reply(session, title, state="answer", tasks=tasks, date=str(date))
        return await self.history_reply(session, plan, context)

    async def history_reply(self, session, plan, context):
        query = plan.history or HistoryQuery()
        if query.continue_previous or query.next_page:
            focus = context.get("focus", {})
            previous_query = focus.get("history_query")
            if focus.get("patient_id") != plan.patient_id or not previous_query:
                raise HTTPException(422, "Please identify which earlier history request to continue.")
            inherited = {key: value for key, value in previous_query.items() if key in HistoryQuery.model_fields}
            changes = query.model_dump(mode="json", include=query.model_fields_set - {"continue_previous", "next_page"})
            if query.next_page:
                changes.update(mode="list", offset=previous_query["offset"] + previous_query["returned_count"])
            query = HistoryQuery.model_validate({**inherited, **changes})
            query.continue_previous = query.next_page = False
        if plan.target_date:
            query = query.model_copy(update={"start_date": plan.target_date, "end_date": plan.target_date})
        if query.start_date and query.end_date and query.start_date > query.end_date:
            raise HTTPException(422, "The history start date is after the end date. Please clarify.")
        filters = query.model_dump(mode="json")
        visits, total, has_more = self.store.patient_history(session["worker_id"], plan.patient_id, filters)
        patient = next(p for p in context["patients"] if p["id"] == plan.patient_id)
        if not visits:
            text = message(session["language"], "No confirmed visits match those dates.",
                           "इन तारीखों में कोई पुष्ट विजिट नहीं मिली।", "આ તારીખોમાં કોઈ પુષ્ટિ કરેલી મુલાકાત મળી નથી.")
        else:
            parts = []
            for visit in visits:
                payload = visit["payload"]
                if query.field == "all":
                    view = await self.localized_visit(payload, session["language"])
                    parts.append(self.render_visit(view, patient, session["language"]))
                else:
                    fields = {"blood_pressure": ("bp_systolic", "bp_diastolic"),
                              "weight_kg": ("weight_kg",), "gestational_weeks": ("gestational_weeks",),
                              "hemoglobin_g_dl": ("hemoglobin_g_dl",)}[query.field]
                    values = {key: payload.get(key) for key in fields}
                    measurements = self.measurement_readback(values, session["language"])
                    if not measurements:
                        measurements = message(session["language"], "That measurement was not recorded.",
                            "वह माप दर्ज नहीं है।", "તે માપ નોંધાયેલું નથી.")
                    parts.append(self.render_visit({"visit_date": payload["visit_date"],
                        "observations": measurements}, patient, session["language"]))
            text = " ".join(parts)
            if query.mode == "compare" and len(visits) < 2:
                text += message(session["language"], " Only one matching visit is available for comparison.",
                    " तुलना के लिए सिर्फ एक विजिट मिली।", " સરખામણી માટે માત્ર એક મુલાકાત મળી.")
            if has_more and query.mode == "list":
                text += message(session["language"], " More visits are available. Ask for the next records.",
                    " और विजिट मौजूद हैं। आगे के रिकॉर्ड पूछ सकती हैं।", " વધુ મુલાકાતો છે. આગળના રેકોર્ડ પૂછી શકો છો.")
        self.store.set_focus(session["id"], plan.patient_id, {**filters, "returned_count": len(visits)})
        return self.reply(session, text, state="answer", patient_id=plan.patient_id, visits=visits,
                          history_query=filters, total=total, has_more=has_more)

    def measurement_readback(self, visit, language):
        parts = []
        if visit.get('bp_systolic') is not None or visit.get('bp_diastolic') is not None:
            parts.append(f"BP: {visit.get('bp_systolic') or '?'}/{visit.get('bp_diastolic') or '?'}.")
        if visit.get('weight_kg') is not None:
            weight = str(visit['weight_kg']).removesuffix('.0')
            parts.append(message(language, f"Weight {weight} kg.", f"वजन {weight} किलो।", f"વજન {weight} કિલો."))
        if visit.get("gestational_weeks") is not None:
            weeks = visit["gestational_weeks"]
            parts.append(message(language, f"Pregnancy {weeks} weeks.", f"गर्भावस्था {weeks} सप्ताह।", f"ગર્ભાવસ્થા {weeks} અઠવાડિયા."))
        if visit.get("hemoglobin_g_dl") is not None:
            hb = visit["hemoglobin_g_dl"]
            parts.append(message(language, f"Hb {hb} g/dL.", f"हीमोग्लोबिन {hb} g/dL।", f"હિમોગ્લોબિન {hb} g/dL."))
        return ' '.join(parts)

    def render_visit(self, visit, patient, language):
        name = english_name(patient) if language == "en-IN" else patient["names"][1 if language == "hi-IN" else 2]
        text = message(language, f"{name}, house {patient['household']}. Visit {visit['visit_date']}.",
                       f"{name}, घर {patient['household']}। विजिट {visit['visit_date']}।",
                       f"{name}, ઘર {patient['household']}. મુલાકાત {visit['visit_date']}.")
        text += " " + without_redundant_readings(visit["observations"], visit)
        measurements = self.measurement_readback(visit, language)
        if measurements:
            text += ' ' + measurements
        if visit.get("not_measured"):
            labels = {"blood_pressure": "BP", "weight_kg": message(language, "weight", "वजन", "વજન"),
                      "gestational_weeks": message(language, "pregnancy weeks", "गर्भावस्था के सप्ताह", "ગર્ભાવસ્થાના અઠવાડિયા"),
                      "hemoglobin_g_dl": "Hb"}
            unavailable = ", ".join(labels[field] for field in visit["not_measured"])
            text += message(language, f" Not measured or unavailable: {unavailable}.",
                            f" माप नहीं लिया या उपलब्ध नहीं: {unavailable}।", f" માપ્યું નથી અથવા ઉપલબ્ધ નથી: {unavailable}.")
        if visit.get("next_visit_date"):
            text += message(language, f" Next visit {visit['next_visit_date']}.", f" अगली विजिट {visit['next_visit_date']}।", f" આગામી મુલાકાત {visit['next_visit_date']}.")
        if visit.get("flags"):
            reasons = [without_redundant_readings(f["reason"], visit) for f in visit["flags"]
                       if norm(f["reason"]).rstrip(".।") not in norm(visit["observations"])]
            text += message(language, " Flagged for ANM review", " ANM समीक्षा के लिए चिन्हित", " ANM સમીક્ષા માટે ચિહ્નિત")
            if any(reasons):
                text += ": " + ". ".join(dict.fromkeys(filter(None, reasons)))
            text = text.rstrip("।. ") + ("।" if language == "hi-IN" else ".")
        return text

    async def next_question(self, plan, context, language, missing, pending):
        if not hasattr(self.planner, "followup") or plan.intent != "report":
            return None
        visit = plan.visit
        if "repeat_bp" in missing or (pending and (not missing or pending["stage"] == "awaiting_confirmation")):
            return None
        topics = list(missing)
        if "observations" in topics:
            topics = ["observations"]
        elif not (pending and pending.get("asked_concern")) and not any(
                f.signal in ("serious_symptom", "urgent_help") for f in visit.flags):
            if missing or visit.flags:
                topics.append("concern")
        if not topics:
            return None
        if not missing:
            topics.append("readback")
        # Scope history after patient resolution. Only a prior summary goes to
        # the question writer, never to the extractor or today's visit fields.
        prior = max((r["payload"] for r in context["visits"]
                     if r["patient_id"] == plan.patient_id and r["payload"]["visit_date"] < str(visit.visit_date)),
                    key=lambda v: v["visit_date"], default=None)
        recent = ({"visit_type": prior.get("visit_type"),
                   "observations": mask_mobile_numbers(prior.get("observations", "")[:240])}
                  if prior else None)
        current = {"visit_type": visit.visit_type, "observations": visit.observations,
                   "unavailable": visit.not_measured, "concerns": [f.signal for f in visit.flags]}
        names = self.draft_patient(plan, context)["names"]
        for name in names:
            if name:
                for summary in (current, recent):
                    if summary and summary.get("observations"):
                        summary["observations"] = re.sub(re.escape(name), "", summary["observations"], flags=re.I)
        try:
            result = await asyncio.wait_for(self.planner.followup(language, current, topics, recent,
                pending and pending.get("prompt")), timeout=3)
            if result and not any(name and norm(name) in norm(result[1]) for name in names):
                return result
        except (TimeoutError, ProviderError):
            return None

    async def save_draft(self, session, plan, source, pending):
        draft_id = pending["id"] if pending else str(uuid.uuid4())
        revision = pending["revision"] + 1 if pending else 1
        context = self.store.context(session["worker_id"])
        retry_bp = False
        if plan.intent == "report":
            if reversed_bp(plan.visit):
                plan.visit.bp_systolic = plan.visit.bp_diastolic = None
                retry_bp = True
            elif pending and pending["asked_field"] == "repeat_bp":
                retry_bp = ("blood_pressure" not in plan.visit.not_measured and
                            (plan.visit.bp_systolic is None or plan.visit.bp_diastolic is None))
        missing = missing_visit_fields(plan)
        if retry_bp:
            missing = ["repeat_bp"] + [key for key in missing if key not in ("blood_pressure", "bp_systolic", "bp_diastolic")]
        question = await self.next_question(plan, context, session["language"], missing, pending)
        if question and question[0] == "concern":
            missing.insert(0, "concern")
        stage = "collecting" if missing else "awaiting_confirmation"
        asked_field = question[0] if question else (missing[0] if missing else None)
        if missing:
            text = question[1] if question else collection_question(asked_field, session["language"])
        elif plan.intent == "report":
            patient = self.draft_patient(plan, context)
            view = await self.localized_visit(plan.visit.model_dump(mode="json"), session["language"])
            text = self.render_visit(view, patient, session["language"])
            measurements = self.measurement_readback(view, session['language'])
            if measurements:
                text += message(session['language'], ' Repeating the measurements to check: ',
                    ' जाँच के लिए माप दोहरा रही हूँ: ', ' તપાસ માટે માપ ફરી કહું છું: ') + measurements
            if pending and pending["stage"] == "awaiting_confirmation":
                old = json.loads(pending["payload"])["visit"]
                changed = {key: view[key] for key in ("weight_kg", "bp_systolic", "bp_diastolic")
                           if view.get(key) is not None and old.get(key) != view[key]}
                if changed:
                    if any(key.startswith("bp_") for key in changed):
                        changed.update({key: view[key] for key in ("bp_systolic", "bp_diastolic")})
                    text = message(session["language"], "Corrected reading: ", "सुधारा हुआ माप: ",
                                   "સુધારેલું માપ: ") + self.measurement_readback(changed, session["language"]) + " " + text
            if plan.new_patient:
                text = message(session["language"], "New patient. ", "नया मरीज। ", "નવા દર્દી. ") + text
        else:
            task = next(t for t in context["tasks"] if t["id"] == plan.task_id)
            reason, = await self.localize_values([task['reason']], session["language"])
            text = reason + ". " + message(session["language"],
                "Mark complete?" if plan.intent == "complete_task" else f"Move to {plan.target_date}?",
                "पूरा चिन्हित करें?" if plan.intent == "complete_task" else f"नई तारीख {plan.target_date} करें?",
                "પૂર્ણ ચિહ્નિત કરવું?" if plan.intent == "complete_task" else f"નવી તારીખ {plan.target_date} કરવી?")
        if not missing:
            text += message(session["language"], " Say confirm to save, or state a correction.",
                            " सही हो तो पुष्टि करें, या सुधार बताएं।", " સાચું હોય તો પુષ્ટિ કરો, અથવા સુધારો જણાવો.")
        with self.store.connect() as db:
            if pending:
                changed = db.execute("UPDATE drafts SET revision=?, payload=?, transcript=?,stage=?,asked_field=? WHERE id=? AND revision=? AND state='pending'",
                    (revision, plan.model_dump_json(), source, stage, asked_field, draft_id, pending["revision"])).rowcount
                if not changed:
                    raise HTTPException(409, "Draft changed; retrieve the latest draft.")
            else:
                try:
                    db.execute("INSERT INTO drafts(id,session_id,revision,payload,transcript,state,stage,asked_field) VALUES(?,?,?,?,?,?,?,?)",
                        (draft_id, session["id"], revision, plan.model_dump_json(), source, "pending", stage, asked_field))
                except sqlite3.IntegrityError as exc:
                    raise HTTPException(409, "A report is already in progress. Retrieve the current draft.") from exc
            db.execute("""INSERT OR REPLACE INTO draft_dialogue(draft_id,prompt,asked_concern)
                VALUES(?,?,?)""", (draft_id, text if missing else None,
                    int(asked_field == "concern" or bool(pending and pending.get("asked_concern")))))
        if plan.patient_id:
            self.store.set_focus(session["id"], plan.patient_id)
        return self.reply(session, text, state=stage, draft_id=draft_id, revision=revision,
                          proposed=plan.model_dump(mode="json"), missing_fields=missing, asked_field=asked_field,
                          question_source=("evon" if question else "fallback") if missing else None)

    def draft_patient(self, plan, context):
        if plan.new_patient:
            person = plan.new_patient
            return {"name": person.name, "names": [person.name] * 3, "household": person.household}
        return next(p for p in context["patients"] if p["id"] == plan.patient_id)

    def confirm(self, session, draft_id, revision):
        with self.store.connect() as db:
            # Serialize confirmation, so repeated calls never insert duplicate visits.
            db.execute("BEGIN IMMEDIATE")
            draft = db.execute("SELECT * FROM drafts WHERE id=? AND session_id=?", (draft_id, session["id"])).fetchone()
            if not draft:
                raise HTTPException(404, "Draft not found.")
            if draft["revision"] != revision:
                raise HTTPException(409, "Read back the latest revision before confirming.")
            if draft["state"] == "confirmed":
                return self.reply(session, message(session["language"], "Already saved.", "पहले ही सेव है।", "પહેલેથી સાચવેલું છે."), state="confirmed")
            if draft["state"] != "pending":
                raise HTTPException(409, "This draft was cancelled.")
            if draft["stage"] == "collecting":
                raise HTTPException(409, "This report still needs details before it can be read back and confirmed.")
            plan = Plan.model_validate_json(draft["payload"])
            if plan.intent == "report":
                if reversed_bp(plan.visit):
                    raise HTTPException(409, "Please repeat both BP readings before saving.")
                patient_id = plan.patient_id
                if plan.new_patient:
                    person = plan.new_patient
                    # The confirmation transaction also serializes duplicate registration checks.
                    existing = db.execute("SELECT * FROM patients WHERE worker_id=?", (session["worker_id"],)).fetchall()
                    match = next((p for p in existing if household_key(p["household"]) == household_key(person.household)
                                  and any(norm(name) == norm(person.name) for name in [p["name"], *json.loads(p["names"])])), None)
                    patient_id = match["id"] if match else str(uuid.uuid4())
                    if not match:
                        db.execute("INSERT INTO patients VALUES(?,?,?,?,?,?)", (patient_id, session["worker_id"], person.name,
                            encode([person.name] * 3), person.household, person.category))
                visit_id = str(uuid.uuid4())
                db.execute("INSERT INTO visits VALUES(?,?,?,?,?,?)", (visit_id, session["worker_id"], patient_id,
                    plan.visit.model_dump_json(), draft["transcript"], time.time()))
                for flag in plan.visit.flags:
                    db.execute("INSERT INTO flags(id,visit_id,worker_id,patient_id,reason,evidence_quote) VALUES(?,?,?,?,?,?)", (
                        str(uuid.uuid4()), visit_id, session["worker_id"], patient_id, flag.reason, flag.evidence_quote))
                if plan.visit.next_visit_date:
                    reason = plan.visit.next_visit_reason or "Follow-up"
                    exists = db.execute("SELECT 1 FROM tasks WHERE worker_id=? AND patient_id=? AND due_date=? AND reason=? AND status='pending'",
                        (session["worker_id"], patient_id, str(plan.visit.next_visit_date), reason)).fetchone()
                    if not exists:
                        db.execute("INSERT INTO tasks(id,worker_id,patient_id,due_date,reason,status,work_type) VALUES(?,?,?,?,?,?,?)", (str(uuid.uuid4()), session["worker_id"], patient_id,
                            str(plan.visit.next_visit_date), reason, "pending", plan.visit.visit_type))
            elif plan.intent == "complete_task":
                db.execute("UPDATE tasks SET status='completed' WHERE id=? AND worker_id=?", (plan.task_id, session["worker_id"]))
            elif plan.intent == "reschedule":
                db.execute("UPDATE tasks SET due_date=? WHERE id=? AND worker_id=?", (str(plan.target_date), plan.task_id, session["worker_id"]))
            db.execute("UPDATE drafts SET state='confirmed' WHERE id=?", (draft_id,))
        if plan.intent == "report":
            self.store.set_focus(session["id"], patient_id)
        return self.reply(session, message(session["language"], "Confirmed and saved.", "पुष्टि हुई और सेव किया।", "પુષ્ટિ થઈ અને સાચવ્યું."), state="confirmed")
