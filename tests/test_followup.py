import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.providers import Evon
from tests.test_guided_history import report, setup, turn


def test_context_followup_and_combined_answer(tmp_path):
    original = "तबीयत पहले से खराब है"
    app, client, path, headers, planner = setup(tmp_path, report(observations=original),
        report(observations=original, not_measured=["blood_pressure", "weight_kg"]), language="hi-IN")
    question = "उन्हें क्या परेशानी हो रही है?"

    async def followup(language, current, topics, recent, last_question):
        assert "concern" in topics and current["observations"] == original
        assert not recent or set(recent) == {"visit_type", "observations"}
        return "concern", question

    planner.followup = followup
    first = turn(client, path, headers, "रीना घर 14 " + original)
    assert first["question_source"] == "evon"
    assert client.get(path + "/draft", headers=headers).json()["prompt"] == question
    result = turn(client, path, headers, "कल शाम से चक्कर आ रहे हैं, वजन 59 kg है, BP नहीं मापा।")
    assert result["state"] == "awaiting_confirmation"
    visit = result["proposed"]["visit"]
    assert "चक्कर" in visit["observations"] and original in visit["observations"]
    assert visit["weight_kg"] == 59 and visit["not_measured"] == ["blood_pressure"]
    assert len(app.state.store.rows("SELECT * FROM visits")) == 1


def test_mismatched_house_does_not_create_draft(tmp_path):
    _, client, path, headers, _ = setup(tmp_path, report(), language="gu-IN")
    assert turn(client, path, headers, "રીનાના ઘર નંબર ૪ પર મુલાકાત")["state"] == "clarification"
    assert client.get(path + "/draft", headers=headers).json() is None


@pytest.mark.parametrize("question", ["What changed?", "Was it 59?", "શું થયું?", "Start medicine?", "Why? What?"])
def test_invalid_generated_question_rejected(question):
    def reply(request):
        content = json.dumps({"topic": "observations", "question": question})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    provider = Evon(Settings(llm_mode="evon"), transport=httpx.MockTransport(reply))
    assert asyncio.run(provider.followup("en-IN", {}, ["observations"], None, "What changed?")) is None
