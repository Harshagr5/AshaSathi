import io
import wave

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import today
from app.main import create_app
from app.models import Plan
from tests.test_workflow import FixedPlanner, login


TEXT = "आज नए मरीज दिव्य के घर 8 पर विजिट की। उसे बुखार है और हालत पहले से खराब है।"


def new_plan(**changes):
    data = {"intent": "report", "new_patient": {"name": "दिव्य", "household": "8", "category": "other"},
            "visit": {"visit_date": str(today()), "observations": TEXT,
                      "flags": [{"reason": "हालत खराब बताई गई है", "evidence_quote": "हालत पहले से खराब है"}]}}
    data.update(changes)
    return data


def make_client(tmp_path, planner=None, gnani=None):
    return TestClient(create_app(Settings(database=tmp_path / "new.sqlite3", worker_pin="1234", anm_pin="5678"),
                                 planner=planner or FixedPlanner(new_plan()), gnani=gnani))


def test_new_patient_visit_and_flag_are_atomic_and_worker_scoped(tmp_path):
    c = make_client(tmp_path)
    sid, h = login(c, language="hi-IN", worker="asha-02")
    base = f"/sessions/{sid}"
    draft = c.post(base + "/turn", headers=h, json={"text": TEXT}).json()
    assert draft["state"] == "awaiting_confirmation" and "नया मरीज" in draft["text"]
    assert "दिव्य" in draft["text"] and "घर 8" in draft["text"]
    assert len(c.get(base + "/records", headers=h).json()["patients"]) == 1
    assert c.post(base + "/turn", headers=h, json={"text": "सही है"}).json()["state"] == "confirmed"
    records = c.get(base + "/records", headers=h).json()
    assert len(records["patients"]) == 2
    new = next(p for p in records["patients"] if p["name"] == "दिव्य")
    assert new["worker_id"] == "asha-02" and new["household"] == "8"
    visit = next(v for v in records["visits"] if v["patient_id"] == new["id"])
    assert visit["payload"]["flags"][0]["evidence_quote"] == "हालत पहले से खराब है"
    # Repeating confirmation cannot create another patient or visit.
    c.post(base + f"/drafts/{draft['draft_id']}/confirm", headers=h, json={"revision": draft["revision"]})
    assert len(c.get(base + "/records", headers=h).json()["patients"]) == 2
    anm = c.post("/anm/sessions", json={"pin": "5678"}).json()
    overview = c.get(f"/anm/{anm['session_id']}/overview", headers={"Authorization": "Bearer " + anm["token"]}).json()
    assert overview["flags"][0]["patient_id"] == new["id"]
    assert overview["flags"][0]["priority_reason"] == "Worsening reported"
    other, oh = login(c, worker="asha-01")
    assert new["id"] not in {p["id"] for p in c.get(f"/sessions/{other}/records", headers=oh).json()["patients"]}


def test_cancel_new_patient_leaves_no_patient_visit_or_flag(tmp_path):
    c = make_client(tmp_path)
    sid, h = login(c, language="hi-IN", worker="asha-02")
    base = f"/sessions/{sid}"
    c.post(base + "/turn", headers=h, json={"text": TEXT})
    assert c.post(base + "/turn", headers=h, json={"text": "रद्द कर दो"}).json()["state"] == "cancelled"
    assert len(c.get(base + "/records", headers=h).json()["patients"]) == 1
    assert c.app.state.store.rows("SELECT * FROM flags") == []


def test_name_and_house_cannot_be_invented(tmp_path):
    c = make_client(tmp_path)
    for text in ["आज दिव्य से मिला", "आज किसी के घर 8 पर गया"]:
        sid, h = login(c, language="hi-IN", worker="asha-02")
        result = c.post(f"/sessions/{sid}/turn", headers=h, json={"text": text})
        assert result.status_code == 200 and result.json()["state"] == "clarification"
        assert c.get(f"/sessions/{sid}/draft", headers=h).json() is None


def test_household_answer_carries_the_unfinished_report(tmp_path):
    class AskHouse:
        async def plan(self, text, context, language, previous):
            if not context["conversation"]:
                return Plan(intent="clarify", clarification="घर का नंबर क्या है?")
            return Plan.model_validate(new_plan())

    c = make_client(tmp_path, planner=AskHouse())
    sid, h = login(c, language="hi-IN", worker="asha-02")
    base = f"/sessions/{sid}"
    first = c.post(base + "/turn", headers=h, json={"text": "आज नए मरीज दिव्य से मिला। उसे बुखार है और हालत पहले से खराब है।"})
    assert first.json()["state"] == "clarification"
    second = c.post(base + "/turn", headers=h, json={"text": "घर 8"})
    assert second.json()["state"] == "awaiting_confirmation"
    assert "दिव्य" in second.json()["text"]


def test_duplicate_new_patient_in_another_session_reuses_same_worker_record(tmp_path):
    c = make_client(tmp_path)
    for _ in range(2):
        sid, h = login(c, language="hi-IN", worker="asha-02")
        c.post(f"/sessions/{sid}/turn", headers=h, json={"text": TEXT})
        c.post(f"/sessions/{sid}/turn", headers=h, json={"text": "सही है"})
    assert len(c.app.state.store.rows("SELECT * FROM patients WHERE worker_id='asha-02'")) == 2
    assert len(c.app.state.store.rows("SELECT * FROM visits WHERE worker_id='asha-02'")) == 2


def test_audio_input_error_returns_transcript_and_spoken_clarification(tmp_path):
    class Speech:
        async def transcribe(self, *args):
            return "आज किसी नए व्यक्ति से मिला"

    c = make_client(tmp_path, gnani=Speech())
    sid, h = login(c, language="hi-IN", worker="asha-02")
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000);wav.writeframes(b"\0\0" * 800)
    result = c.post(f"/sessions/{sid}/audio", headers=h, files={"file": ("test.wav", audio.getvalue(), "audio/wav")})
    assert result.status_code == 200
    assert result.json()["transcript"] == "आज किसी नए व्यक्ति से मिला"
    assert result.json()["state"] == "clarification" and "नाम" in result.json()["text"]


def test_another_new_person_does_not_overwrite_the_active_draft(tmp_path):
    c = make_client(tmp_path)
    sid, h = login(c, language="hi-IN", worker="asha-02")
    base = f"/sessions/{sid}"
    original = c.post(base + "/turn", headers=h, json={"text": TEXT}).json()
    c.app.state.service.planner = FixedPlanner(new_plan(new_patient={"name": "राज", "household": "9", "category": "other"}))
    reply = c.post(base + "/turn", headers=h, json={"text": "अब नए मरीज राज के घर 9 पर विजिट की।"})
    assert reply.status_code == 200 and reply.json()["state"] == "clarification"
    pending = c.get(base + "/draft", headers=h).json()
    assert pending["id"] == original["draft_id"] and pending["payload"]["new_patient"]["name"] == "दिव्य"


def test_new_patient_priority_when_planner_omits_flag(tmp_path):
    plan = new_plan()
    plan["visit"]["flags"] = []
    c = make_client(tmp_path, FixedPlanner(plan))
    sid, h = login(c, language="hi-IN", worker="asha-02")
    path = f"/sessions/{sid}/turn"
    draft = c.post(path, headers=h, json={"text": TEXT}).json()
    assert draft["state"] == "awaiting_confirmation"
    assert not c.app.state.store.rows("SELECT * FROM flags")
    assert c.post(path, headers=h, json={"text": "सही है"}).json()["state"] == "confirmed"
    anm = c.post("/anm/sessions", json={"pin": "5678"}).json()
    url = f"/anm/{anm['session_id']}"
    headers = {"Authorization": "Bearer " + anm["token"]}
    flag, = c.get(url + "/overview", headers=headers).json()["flags"]
    assert flag["priority_reason"] == "Worsening reported"
    assert flag["evidence_quote"] in TEXT
    assert c.post(url + "/flags/" + flag["id"] + "/review", headers=headers,
                  json={"status": "reviewed", "note": "Checked report"}).is_success
    assert c.get(url + "/overview", headers=headers).json()["flags"][0]["priority_reason"] is None
