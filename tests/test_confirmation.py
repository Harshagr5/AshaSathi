import io
import json
import wave

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Plan
from app.providers import SAMPLES


@pytest.fixture
def draft_client(tmp_path):
    app = create_app(Settings(database=tmp_path / "confirm.sqlite3", llm_mode="fixture",
                              worker_pin="1234", gnani_api_key=""))
    client = TestClient(app)
    login = client.post("/sessions", json={"worker_id": "asha-01", "pin": "1234", "language": "hi-IN"}).json()
    base = f"/sessions/{login['session_id']}"
    headers = {"Authorization": "Bearer " + login["token"]}
    draft = client.post(base + "/turn", headers=headers, json={"text": SAMPLES["hi-IN"]["report"]}).json()
    assert draft["state"] == "awaiting_confirmation"
    return client, base, headers, draft


class NoModelCall:
    async def plan(self, *args):
        raise AssertionError("A clear confirmation must not be passed to the extraction model")


@pytest.mark.parametrize("reply", [
    "सही है", "ठीक है", "सही है ठीक है", "हाँ, सही है।", "जी हां सही है",
    "  सही   है। ठीक है!  ", "सेव कर दो", "theek he", "sahi hai theek hai",
    "yes that's correct", "okay, save it", "હા સાચું છે", "બરાબર છે", "ઠીક છે",
])
def test_natural_confirmation_saves_unchanged_draft_once(draft_client, reply):
    client, base, headers, draft = draft_client
    client.app.state.service.planner = NoModelCall()
    response = client.post(base + "/turn", headers=headers, json={"text": reply})
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "confirmed"
    assert client.get(base + "/draft", headers=headers).json() is None
    visits = client.get(base + "/records", headers=headers).json()["visits"]
    assert len(visits) == 2  # One seeded prior visit plus the new confirmed visit.
    assert visits[0]["payload"] == draft["proposed"]["visit"]
    assert visits[0]["transcript"] == SAMPLES["hi-IN"]["report"]
    # Repeating the affirmation cannot save a second record or start a new draft.
    response = client.post(base + "/turn", headers=headers, json={"text": reply})
    assert response.status_code == 200
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 2


@pytest.mark.parametrize("reply", [
    "सही नहीं है", "नहीं सही है", "ठीक नहीं है", "सही है लेकिन बीपी गलत है",
    "सही है पर बीपी 135/85 है", "हाँ एक सुधार है", "theek nahi hai",
    "no that's not correct", "okay but change the weight", "do not save",
    "સાચું નથી", "બરાબર નથી", "હા પણ વજન બદલો", "बच्चे के खाने में सुधार नहीं है",
])
def test_negation_and_corrections_do_not_save(draft_client, reply):
    client, base, headers, draft = draft_client
    result = client.post(base + "/turn", headers=headers, json={"text": reply})
    assert result.status_code == 200
    assert result.json().get("state") != "confirmed"
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1
    pending = client.get(base + "/draft", headers=headers).json()
    assert pending["id"] == draft["draft_id"] and pending["state"] == "pending"


def test_affirmative_with_a_correction_revises_instead_of_saving(draft_client):
    client, base, headers, draft = draft_client
    revised = json.loads(json.dumps(draft["proposed"]))
    revised["visit"].update(bp_systolic=135, bp_diastolic=85, observations="सुधारा गया बीपी 135/85 है।")

    class CorrectionModel:
        async def plan(self, *args):
            return Plan.model_validate(revised)

    client.app.state.service.planner = CorrectionModel()
    response = client.post(base + "/turn", headers=headers, json={"text": "सही है, लेकिन बीपी 135/85 है।"})
    assert response.json()["state"] == "awaiting_confirmation"
    assert response.json()["revision"] == 2
    assert response.json()["proposed"]["visit"]["bp_systolic"] == 135
    assert len(client.get(base + "/records", headers=headers).json()["visits"]) == 1


def test_audio_confirmation_saves_without_button(tmp_path):
    class SpeechStub:
        async def transcribe(self, *args):
            return "सही है ठीक है।"

    app = create_app(Settings(database=tmp_path / "audio.sqlite3", llm_mode="fixture", worker_pin="1234"), gnani=SpeechStub())
    client = TestClient(app)
    login = client.post("/sessions", json={"worker_id": "asha-01", "pin": "1234", "language": "hi-IN"}).json()
    base = f"/sessions/{login['session_id']}"
    headers = {"Authorization": "Bearer " + login["token"]}
    client.post(base + "/turn", headers=headers, json={"text": SAMPLES["hi-IN"]["report"]})
    client.app.state.service.planner = NoModelCall()
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 800)
    result = client.post(base + "/audio", headers=headers, files={"file": ("confirm.wav", audio.getvalue(), "audio/wav")})
    assert result.status_code == 200
    assert result.json()["state"] == "confirmed"
    assert client.get(base + "/draft", headers=headers).json() is None
