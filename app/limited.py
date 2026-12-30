"""Conservative local commands when a remote planner cannot process a turn."""
import re
from datetime import timedelta

from app.db import today
from app.dialogue import normalize_reply
from app.models import Plan
from app.providers import SAMPLES

_TODAY = {normalize_reply(s["schedule"]) for s in SAMPLES.values()} | {
    "todays visits", "today s visits", "today visits", "todays schedule", "my visits today",
    "who should i visit today", "आज की विजिट", "आज किसके घर जाना है", "આજની મુલાકાતો",
}
_TOMORROW = {
    "tomorrows visits", "tomorrows schedule", "who should i visit tomorrow",
    "who do i need to visit tomorrow", "कल की विजिट", "कल मुझे किसके घर जाना है",
    "આવતી કાલની મુલાકાતો", "આવતીકાલે મારે કોના ઘરે જવાનું છે",
}


class LocalCommands:
    async def plan(self, text, context, language, previous=None):
        key = normalize_reply(text)
        if key in _TODAY or key in _TOMORROW:
            return Plan(intent="schedule", target_date=today() + timedelta(days=int(key in _TOMORROW)))
        if previous and previous["stage"] == "collecting" and previous["plan"]["intent"] == "report":
            value = text.strip().rstrip("।.").strip().casefold()
            field = previous["asked_field"]
            changes = {}
            if field in ("blood_pressure", "repeat_bp"):
                pair = re.fullmatch(r"(?:(?:bp|बीपी|બીપી)\s*:?\s*)?(\d{2,3})\s*/\s*(\d{2,3})", value)
                if pair and all(0 < int(n) <= 400 for n in pair.groups()):
                    changes = dict(zip(("bp_systolic", "bp_diastolic"), map(int, pair.groups())))
            elif field == "weight_kg":
                weight = re.fullmatch(r"(?:(?:weight|वजन|વજન)\s*:?\s*)?(\d{1,3}(?:\.\d+)?)\s*(?:kg|किलो|કિલો)?", value)
                if weight and 0 < float(weight[1]) <= 500:
                    changes = {"weight_kg": float(weight[1])}
            if changes:
                current = previous["plan"]
                return Plan.model_validate({**current, "visit": {**current["visit"], **changes}})
        # Separate from clarification so this unsupported utterance cannot supply
        # evidence to a subsequent visit when the remote planner recovers.
        return None
