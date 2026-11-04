import json
import re
import time
import unicodedata
import uuid
from copy import deepcopy

from fastapi import HTTPException

from app.db import encode, today
from app.date_text import natural_dates
from app.dialogue import cancellation_is_negated, is_cancellation, is_confirmation, confirmation_needs_caution
from app.models import Plan
from app.localization import known_translation, needs_translation


def norm(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def household_key(value):
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in norm(value))
    return text.lstrip("0") or "0"


def message(language, en, hi, gu):
    return {"en-IN": en, "hi-IN": hi, "gu-IN": gu}[language]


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
                translated = await self.planner.localize(chunk, language)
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
        rows = self.store.rows("SELECT * FROM drafts WHERE session_id=? AND state='pending'", (sid,))
        return rows[0] if rows else None

    def cancel(self, session):
        with self.store.connect() as db:
            count = db.execute("UPDATE drafts SET state='cancelled' WHERE session_id=? AND state='pending'", (session["id"],)).rowcount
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
            # A correction can inherit the previously resolved patient. Otherwise a
            # roster name/identifier must actually be present in the caller's words.
            inherited = previous and previous["plan"].get("patient_id") == plan.patient_id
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
            for field in ("bp_systolic", "bp_diastolic", "weight_kg"):
                value = getattr(visit, field)
                if value is not None and float(value) not in spoken_numbers:
                    raise HTTPException(422, f"Please repeat {field} clearly. Its value was not found in the transcript.")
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
        try:
            result = await self._turn(session, text)
        except HTTPException as error:
            pending_conflict = error.status_code == 409 and str(error.detail).startswith("Confirm or cancel the current draft")
            if error.status_code != 422 and not pending_conflict:
                raise
            questions = {
                "Please identify the patient by name and household.": ("Please say the person's name and household. New patients can also be added after confirmation.", "नाम और घर नंबर बताएं। नया मरीज भी पुष्टि के बाद जोड़ा जा सकता है।", "નામ અને ઘર નંબર જણાવો. નવા દર્દીને પણ પુષ્ટિ પછી ઉમેરી શકાય છે."),
                "Please repeat the new patient's name clearly.": ("Please repeat the new person's name clearly.", "कृपया नए मरीज का नाम साफ़-साफ़ दोहराएं।", "કૃપા કરીને નવા દર્દીનું નામ સ્પષ્ટ રીતે ફરી કહો."),
                "Please repeat the household number clearly.": ("What is the household number?", "घर का नंबर क्या है?", "ઘરનો નંબર શું છે?"),
                "Confirm or cancel the current draft before starting a different update.": ("Please confirm or cancel the current report before starting another person's report.", "पहले मौजूदा रिपोर्ट की पुष्टि करें या रद्द करें, फिर दूसरे मरीज की रिपोर्ट बताएं।", "પહેલાં હાલના અહેવાલની પુષ્ટિ કરો અથવા રદ કરો, પછી બીજા દર્દીનો અહેવાલ આપો."),
            }
            question = questions.get(str(error.detail), (str(error.detail), "यह जानकारी स्पष्ट नहीं हुई। कृपया नाम, घर नंबर और बदली हुई जानकारी साफ़-साफ़ दोहराएं।", "વિગતો સ્પષ્ટ થઈ નથી. કૃપા કરીને નામ, ઘર નંબર અને સુધારો ફરી જણાવો."))
            result = self.reply(session, message(session["language"], *question), state="clarification")
        self.store.record_exchange(session["id"], text, result)
        return result

    async def _turn(self, session, text):
        language, sid = session["language"], session["id"]
        pending = self.pending(sid)
        if is_confirmation(text):
            if pending:
                return self.confirm(session, pending["id"], pending["revision"])
            return self.reply(session, message(language, "There is no draft to confirm.", "पुष्टि के लिए कोई ड्राफ्ट नहीं है।", "પુષ્ટિ કરવા માટે કોઈ ડ્રાફ્ટ નથી."))
        if is_cancellation(text):
            return self.cancel(session)
        context = self.store.context(session["worker_id"])
        context["conversation"] = self.store.conversation(sid)
        previous = {"plan": json.loads(pending["payload"]), "transcript": pending["transcript"]} if pending else None
        if pending and not confirmation_needs_caution(text) and hasattr(self.planner, 'confirms_draft'):
            if await self.planner.confirms_draft(text, language, previous):
                return self.confirm(session, pending['id'], pending['revision'])
        plan = await self.planner.plan(text, context, language, previous)
        if plan.intent == "cancel":
            if cancellation_is_negated(text):
                return self.reply(session, message(language,
                    "The draft is unchanged. Confirm to save, or tell me a correction.",
                    "ड्राफ्ट बदला नहीं है। सेव करने के लिए पुष्टि करें, या सुधार बताएं।",
                    "ડ્રાફ્ટ બદલ્યો નથી. સાચવવા માટે પુષ્ટિ કરો અથવા સુધારો જણાવો."), state="clarification")
            return self.cancel(session)
        source = pending["transcript"] + "\nCorrection: " + text if pending else text
        if plan.new_patient and not pending:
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
                title += message(language, f" {p['name']}, house {p['household']}, {task['due_date']}, {reason}.",
                    f" {p['names'][1]}, घर {p['household']}, {task['due_date']}, {reason}।",
                    f" {p['names'][2]}, ઘર {p['household']}, {task['due_date']}, {reason}.")
            return self.reply(session, title, state="answer", tasks=tasks, date=str(date))
        visits = [v for v in context["visits"] if v["patient_id"] == plan.patient_id]
        visits.sort(key=lambda v: (v["payload"]["visit_date"], v["created"]), reverse=True)
        if not visits:
            return self.reply(session, message(language, "No confirmed visits found.", "कोई पुष्ट विजिट नहीं मिली।", "કોઈ પુષ્ટિ કરેલી મુલાકાત મળી નથી."), visits=[])
        p = next(p for p in context["patients"] if p["id"] == plan.patient_id)
        view = await self.localized_visit(visits[0]["payload"], language)
        return self.reply(session, self.render_visit(view, p, language), state="answer", visits=visits)

    def measurement_readback(self, visit, language):
        parts = []
        if visit.get('bp_systolic') is not None or visit.get('bp_diastolic') is not None:
            parts.append(f"BP: {visit.get('bp_systolic') or '?'}/{visit.get('bp_diastolic') or '?'}.")
        if visit.get('weight_kg') is not None:
            weight = str(visit['weight_kg']).removesuffix('.0')
            parts.append(message(language, f"Weight {weight} kg.", f"वजन {weight} किलो।", f"વજન {weight} કિલો."))
        return ' '.join(parts)

    def render_visit(self, visit, patient, language):
        name = patient["name"] if language == "en-IN" else patient["names"][1 if language == "hi-IN" else 2]
        text = message(language, f"{name}, house {patient['household']}. Visit {visit['visit_date']}.",
                       f"{name}, घर {patient['household']}। विजिट {visit['visit_date']}।",
                       f"{name}, ઘર {patient['household']}. મુલાકાત {visit['visit_date']}.")
        text += " " + visit["observations"]
        measurements = self.measurement_readback(visit, language)
        if measurements:
            text += ' ' + measurements
        if visit.get("next_visit_date"):
            text += message(language, f" Next visit {visit['next_visit_date']}.", f" अगली विजिट {visit['next_visit_date']}।", f" આગામી મુલાકાત {visit['next_visit_date']}.")
        if visit.get("flags"):
            text += message(language, " Flagged for ANM review: ", " ANM समीक्षा के लिए चिन्हित: ", " ANM સમીક્ષા માટે ચિહ્નિત: ")
            text += "; ".join(f["reason"] for f in visit["flags"])
        return text

    async def save_draft(self, session, plan, source, pending):
        draft_id = pending["id"] if pending else str(uuid.uuid4())
        revision = pending["revision"] + 1 if pending else 1
        context = self.store.context(session["worker_id"])
        if plan.intent == "report":
            patient = self.draft_patient(plan, context)
            view = await self.localized_visit(plan.visit.model_dump(mode="json"), session["language"])
            text = self.render_visit(view, patient, session["language"])
            measurements = self.measurement_readback(view, session['language'])
            if measurements:
                text += message(session['language'], ' Repeating the measurements to check: ',
                    ' जाँच के लिए माप दोहरा रही हूँ: ', ' તપાસ માટે માપ ફરી કહું છું: ') + measurements
            if plan.new_patient:
                text = message(session["language"], "New patient. ", "नया मरीज। ", "નવા દર્દી. ") + text
        else:
            task = next(t for t in context["tasks"] if t["id"] == plan.task_id)
            reason, = await self.localize_values([task['reason']], session["language"])
            text = reason + ". " + message(session["language"],
                "Mark complete?" if plan.intent == "complete_task" else f"Move to {plan.target_date}?",
                "पूरा चिन्हित करें?" if plan.intent == "complete_task" else f"नई तारीख {plan.target_date} करें?",
                "પૂર્ણ ચિહ્નિત કરવું?" if plan.intent == "complete_task" else f"નવી તારીખ {plan.target_date} કરવી?")
        text += message(session["language"], " Say confirm to save, or state a correction.",
                        " सही हो तो पुष्टि करें, या सुधार बताएं।", " સાચું હોય તો પુષ્ટિ કરો, અથવા સુધારો જણાવો.")
        with self.store.connect() as db:
            if pending:
                changed = db.execute("UPDATE drafts SET revision=?, payload=?, transcript=? WHERE id=? AND revision=? AND state='pending'",
                    (revision, plan.model_dump_json(), source, draft_id, pending["revision"])).rowcount
                if not changed:
                    raise HTTPException(409, "Draft changed; retrieve the latest draft.")
            else:
                db.execute("INSERT INTO drafts VALUES(?,?,?,?,?,?)", (draft_id, session["id"], revision,
                    plan.model_dump_json(), source, "pending"))
        return self.reply(session, text, state="awaiting_confirmation", draft_id=draft_id, revision=revision,
                          proposed=plan.model_dump(mode="json"))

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
            plan = Plan.model_validate_json(draft["payload"])
            if plan.intent == "report":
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
        return self.reply(session, message(session["language"], "Confirmed and saved.", "पुष्टि हुई और सेव किया।", "પુષ્ટિ થઈ અને સાચવ્યું."), state="confirmed")
