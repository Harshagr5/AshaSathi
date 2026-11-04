import pytest

from app.models import Plan
from tests.test_confirmation import draft_client, NoModelCall


@pytest.mark.parametrize("text", [
    "रद्द", "रद्द कर दो", "रद्द करदो", "रद्द करो।", "रद्द कर दीजिए!",
    "रिपोर्ट रद्द कर दो", "कैंसिल कर दो", "radh kardo", "radd kar do",
    "cancel it", "please cancel it", "discard this draft", "રદ કરો", "રદ કરી દો",
])
def test_cancel_variations_discard_only_pending_draft(draft_client, text):
    client, base, headers, draft = draft_client
    client.app.state.service.planner = NoModelCall()
    response = client.post(base + "/turn", headers=headers, json={"text": text})
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "cancelled"
    assert client.get(base + "/draft", headers=headers).json() is None
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1
    assert client.post(base + f"/drafts/{draft['draft_id']}/confirm", headers=headers,
                       json={"revision": draft["revision"]}).status_code == 409
    # Repetition never affects an already saved visit.
    assert client.post(base + "/turn", headers=headers, json={"text": text}).status_code == 200
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1


def test_unlisted_paraphrase_uses_model_with_previous_draft(draft_client):
    client, base, headers, draft = draft_client

    class CancellationModel:
        async def plan(self, text, context, language, previous):
            assert previous["plan"]["patient_id"] == draft["proposed"]["patient_id"]
            assert text == "मैंने अपना विचार बदल लिया, यह वाली रिपोर्ट छोड़ दीजिए"
            return Plan(intent="cancel")

    client.app.state.service.planner = CancellationModel()
    response = client.post(base + "/turn", headers=headers,
                           json={"text": "मैंने अपना विचार बदल लिया, यह वाली रिपोर्ट छोड़ दीजिए"})
    assert response.json()["state"] == "cancelled"
    assert client.get(base + "/draft", headers=headers).json() is None
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1


@pytest.mark.parametrize("text", ["रद्द मत करो", "रद्द नहीं करना", "मत रद्द करो", "don't cancel it", "do not discard this draft", "radh mat karo", "રદ ન કરો", "રદ ના કરશો"])
def test_negation_keeps_draft_even_if_model_misclassifies(draft_client, text):
    client, base, headers, draft = draft_client

    class WrongModel:
        async def plan(self, *args):
            return Plan(intent="cancel")

    client.app.state.service.planner = WrongModel()
    response = client.post(base + "/turn", headers=headers, json={"text": text})
    assert response.json()["state"] == "clarification"
    assert client.get(base + "/draft", headers=headers).json()["id"] == draft["draft_id"]
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1
