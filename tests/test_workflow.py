import asyncio
import io
import json
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import today
from app.main import create_app
from app.models import Plan
from app.providers import Gnani, ProviderError, Qwen, SAMPLES


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Settings(database=tmp_path / "test.sqlite3", llm_mode="fixture", gnani_api_key="")))


def login(client, language="en-IN", worker="asha-01"):
    r = client.post("/sessions", json={"worker_id": worker, "pin": "1234", "language": language})
    assert r.status_code == 200, r.text
    auth = r.json()
    return auth["session_id"], {"Authorization": "Bearer " + auth["token"]}


@pytest.mark.parametrize("language", ["hi-IN", "en-IN", "gu-IN"])
def test_confirm_correct_idempotent_and_schedule(client, language):
    sid, headers = login(client, language)
    path = f"/sessions/{sid}"
    sample = SAMPLES[language]
    initial = len(client.get(path + "/records", headers=headers).json()["visits"])
    result = client.post(path + "/turn", headers=headers, json={"text": sample["report"]})
    assert result.status_code == 200, result.text
    draft = result.json()
    assert draft["llm_mode"] == "fixture"
    assert len(client.get(path + "/records", headers=headers).json()["visits"]) == initial
    corrected = client.post(path + "/turn", headers=headers, json={"text": sample["correction"]}).json()
    assert corrected["proposed"]["visit"]["bp_systolic"] == 135
    assert corrected["proposed"]["visit"]["weight_kg"] == 58
    confirm_url = path + f"/drafts/{draft['draft_id']}/confirm"
    assert client.post(confirm_url, headers=headers, json={"revision": 1}).status_code == 409
    for _ in range(2):
        assert client.post(confirm_url, headers=headers, json={"revision": 2}).status_code == 200
    assert len(client.get(path + "/records", headers=headers).json()["visits"]) == initial + 1
    schedule = client.post(path + "/turn", headers=headers, json={"text": sample["schedule"]}).json()
    assert schedule["date"] == str(today())
    assert {t["id"] for t in schedule["tasks"]} == {"task-01"}


def test_worker_and_session_isolation(client):
    a, ha = login(client)
    b, hb = login(client, worker="asha-02")
    assert client.get(f"/sessions/{a}/records", headers=hb).status_code == 401
    assert client.get(f"/sessions/{a}/records").status_code in (401, 403)
    records = client.get(f"/sessions/{b}/records", headers=hb).json()
    assert {p["id"] for p in records["patients"]} == {"p-04"}
    assert client.post(f"/sessions/{b}/turn", headers=hb, json={"text": SAMPLES["en-IN"]["report"]}).status_code == 403
    assert client.get(f"/anm/{a}/overview", headers=ha).status_code == 403


def test_flags_only_after_confirmation_and_anm_review(client):
    sid, headers = login(client)
    result = client.post(f"/sessions/{sid}/turn", headers=headers, json={"text": SAMPLES["en-IN"]["concern"]}).json()
    anm = client.post("/anm/sessions", json={"pin": "5678"}).json()
    ah = {"Authorization": "Bearer " + anm["token"]}
    url = f"/anm/{anm['session_id']}/overview"
    assert client.get(url, headers=ah).json()["flags"] == []
    assert client.post(f"/sessions/{sid}/turn", headers=headers, json={"text": "confirm"}).json()["state"] == "confirmed"
    flags = client.get(url, headers=ah).json()["flags"]
    assert len(flags) == 1
    assert flags[0]["evidence_quote"] in SAMPLES["en-IN"]["concern"]
    reviewed = client.post(f"/anm/{anm['session_id']}/flags/{flags[0]['id']}/review", headers=ah,
                          json={"status": "follow_up", "note": "Synthetic ANM follow-up recorded."})
    assert reviewed.status_code == 200
    assert client.get(url, headers=ah).json()["flags"][0]["status"] == "follow_up"


def test_cancel_and_missing_speech_key(client):
    sid, headers = login(client)
    base = f"/sessions/{sid}"
    draft = client.post(base + "/turn", headers=headers, json={"text": SAMPLES["en-IN"]["report"]}).json()
    client.post(base + "/turn", headers=headers, json={"text": "cancel"})
    assert client.post(base + f"/drafts/{draft['draft_id']}/confirm", headers=headers, json={"revision": 1}).status_code == 409
    assert client.post(base + "/speech", headers=headers, json={"text": "Hello"}).status_code == 503
    assert client.post(base + "/audio", headers=headers, files={"file": ("bad.wav", b"invalid")}).status_code == 422


class FixedPlanner:
    def __init__(self, plan):
        self.value = Plan.model_validate(plan)

    async def plan(self, *args):
        return self.value


def test_kamla_concern_draft_retrieval_and_hindi_confirmation(tmp_path):
    text = "आज कमला के घर 9 पर विजिट की। उसका बच्चा दूध नहीं पी रहा और हालत पहले से खराब है।"
    plan = {"intent": "report", "patient_id": "p-02", "visit": {
        "visit_type": "postnatal", "visit_date": str(today()), "observations": text,
        "flags": [{"reason": "बच्चे की हालत खराब बताई गई है", "evidence_quote": "बच्चा दूध नहीं पी रहा"}]}}
    c = TestClient(create_app(Settings(database=tmp_path / "test.sqlite3"), planner=FixedPlanner(plan)))
    sid, headers = login(c, language="hi-IN")
    path = f"/sessions/{sid}"
    draft = c.post(path + "/turn", headers=headers, json={"text": text}).json()
    assert draft["state"] == "awaiting_confirmation"
    anm = c.post("/anm/sessions", json={"pin": "5678"}).json()
    ah = {"Authorization": "Bearer " + anm["token"]}
    overview = f"/anm/{anm['session_id']}/overview"
    assert c.get(overview, headers=ah).json()["flags"] == []
    restored = c.get(path + "/draft", headers=headers).json()
    assert restored["id"] == draft["draft_id"] and restored["revision"] == draft["revision"]
    assert restored["payload"]["visit"]["flags"] == plan["visit"]["flags"]
    assert c.post(path + "/turn", headers=headers, json={"text": "सही है।"}).json()["state"] == "confirmed"
    c.post(path + "/turn", headers=headers, json={"text": "सही है।"})
    flags = c.get(overview, headers=ah).json()["flags"]
    assert len(flags) == 1 and flags[0]["name"] == "Kamla Patel" and flags[0]["status"] == "pending"
    assert c.get(path + "/draft", headers=headers).json() is None


@pytest.mark.parametrize("field,value", [("weight_kg", 99), ("bp_systolic", 199)])
def test_reject_invented_measurements(tmp_path, field, value):
    planner = FixedPlanner({"intent": "report", "patient_id": "p-01", "visit": {
        "visit_date": str(today()), "observations": "Reena visit", field: value}})
    c = TestClient(create_app(Settings(database=tmp_path / "test.sqlite3"), planner=planner))
    sid, h = login(c)
    r = c.post(f"/sessions/{sid}/turn", headers=h, json={"text": "Reena household 14. BP 130/80, weight 58 kg."})
    assert r.status_code == 200 and r.json()["state"] == "clarification"
    assert len(c.get(f"/sessions/{sid}/records", headers=h).json()["visits"]) == 1


def test_reject_unsupported_flag(tmp_path):
    planner = FixedPlanner({"intent": "report", "patient_id": "p-01", "visit": {
        "visit_date": str(today()), "observations": "Routine visit", "flags": [
            {"reason": "Concern", "evidence_quote": "invented fever"}]}})
    c = TestClient(create_app(Settings(database=tmp_path / "test.sqlite3"), planner=planner))
    sid, h = login(c)
    response = c.post(f"/sessions/{sid}/turn", headers=h, json={"text": "Reena household 14. Routine visit."})
    assert response.status_code == 200 and response.json()["state"] == "clarification"
    assert c.get(f"/sessions/{sid}/draft", headers=h).json() is None


@pytest.mark.parametrize("intent", ["complete_task", "reschedule"])
def test_task_updates_require_confirmation(tmp_path, intent):
    plan = {"intent": intent, "task_id": "task-01", "target_date": str(today())}
    c = TestClient(create_app(Settings(database=tmp_path / "test.sqlite3"), planner=FixedPlanner(plan)))
    sid, h = login(c)
    result = c.post(f"/sessions/{sid}/turn", headers=h, json={"text": "Update task-01"})
    assert result.status_code == 200, result.text
    before = c.get(f"/sessions/{sid}/records", headers=h).json()["tasks"][0]
    assert before["status"] == "pending"
    assert c.post(f"/sessions/{sid}/turn", headers=h, json={"text": "confirm"}).status_code == 200
    after = c.get(f"/sessions/{sid}/records", headers=h).json()["tasks"][0]
    assert after["status"] == ("completed" if intent == "complete_task" else "pending")


def test_gnani_requests_and_binary_response():
    seen = []
    audio = io.BytesIO()
    with wave.open(audio, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\x00\x00" * 800)

    def handle(req):
        seen.append(req)
        assert req.headers["X-API-Key-ID"] == "test-key"
        if req.url.path == "/stt/v3":
            assert b"gu-IN" in req.content and b"audio_file" in req.content
            return httpx.Response(200, json={"success": True, "transcript": "રીના ઘર 14", "model": "prisma-v3.0"})
        payload = json.loads(req.content)
        assert payload["voice"] == "Falak" and payload["language"] == "gu-IN"
        assert payload["audio_config"]["sample_rate"] == 8000
        return httpx.Response(200, content=audio.getvalue(), headers={"content-type": "audio/wav"})

    provider = Gnani(Settings(gnani_api_key="test-key", tts_model="timbre-v2.5"), transport=httpx.MockTransport(handle))
    assert asyncio.run(provider.transcribe(audio.getvalue(), "test.wav", "gu-IN")) == "રીના ઘર 14"
    assert asyncio.run(provider.synthesize("નમસ્તે", "gu-IN")) == audio.getvalue()
    assert len(seen) == 2


def test_qwen_uses_only_configured_api_and_validates_json():
    def handle(req):
        assert str(req.url) == "http://127.0.0.1:8001/v1/chat/completions"
        payload = json.loads(req.content)
        assert payload["model"] == "ashasathi-qwen"
        assert payload["response_format"]["type"] == "json_schema"
        evidence = payload["response_format"]["json_schema"]["schema"]["$defs"]["Flag"]["properties"]["evidence_quote"]
        assert evidence["enum"] == ["today"]
        assert req.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent":"schedule"}'}}]})

    provider = Qwen(Settings(llm_api_key="test-key"), transport=httpx.MockTransport(handle))
    assert asyncio.run(provider.plan("today", {}, "en-IN")).intent == "schedule"
    bad = Qwen(Settings(), transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not JSON"}}]})))
    with pytest.raises(ProviderError):
        asyncio.run(bad.plan("today", {}, "en-IN"))


def test_gnani_finalizes_streaming_wav_header():
    audio = io.BytesIO()
    with wave.open(audio, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(8000)
        target.writeframes(b"\x00\x00" * 800)
    streamed = bytearray(audio.getvalue())
    streamed[4:8] = b"\xff" * 4
    data_position = streamed.index(b"data")
    streamed[data_position + 4:data_position + 8] = b"\xff" * 4
    provider = Gnani(Settings(gnani_api_key="test-key"), transport=httpx.MockTransport(
        lambda req: httpx.Response(200, content=bytes(streamed))))
    result = asyncio.run(provider.synthesize("Hello", "en-IN"))
    with wave.open(io.BytesIO(result), "rb") as verified:
        assert verified.getnframes() == 800
        assert verified.readframes(800) == b"\x00\x00" * 800
