import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers import Fixture, Qwen, SAMPLES, conversation_window


def test_history_reaches_planner_and_survives_restart_with_session_isolation(tmp_path):
    class RecordingFixture(Fixture):
        def __init__(self):
            self.contexts = []

        async def plan(self, text, context, language, previous=None):
            self.contexts.append(context)
            return await super().plan(text, context, language, previous)

    settings = Settings(database=tmp_path / "history.sqlite3", llm_mode="fixture", worker_pin="1234")
    planner = RecordingFixture()
    client = TestClient(create_app(settings, planner=planner))
    login = client.post("/sessions", json={"worker_id": "asha-01", "pin": "1234", "language": "hi-IN"}).json()
    headers = {"Authorization": "Bearer " + login["token"]}
    base = f"/sessions/{login['session_id']}"
    sample = SAMPLES["hi-IN"]
    for text in [sample["schedule"], sample["report"], "रद्द कर दो"]:
        assert client.post(base + "/turn", headers=headers, json={"text": text}).status_code == 200
    assert planner.contexts[0]["conversation"] == []
    assert planner.contexts[1]["conversation"][0]["text"] == sample["schedule"]
    assert len(planner.contexts[1]["conversation"]) == 2  # No duplicate current turn.
    history = client.get(base + "/conversation", headers=headers).json()
    assert len(history) == 6 and history[-1]["state"] == "cancelled"
    assert history[-2]["text"] == "रद्द कर दो"
    restarted = TestClient(create_app(settings))
    assert restarted.get(base + "/conversation", headers=headers).json() == history
    other = client.post("/sessions", json={"worker_id": "asha-02", "pin": "1234", "language": "hi-IN"}).json()
    other_headers = {"Authorization": "Bearer " + other["token"]}
    assert client.get(base + "/conversation", headers=other_headers).status_code == 401
    assert client.get(f"/sessions/{other['session_id']}/conversation", headers=other_headers).json() == []


def test_qwen_receives_history_as_data_separate_from_records_and_evidence():
    history = [{"role": "user", "text": "आज की विजिट बताओ", "state": None},
               {"role": "assistant", "text": "रीना के घर जाना है", "state": "answer"}]
    context = {"patients": [], "visits": [], "tasks": [], "today": "2026-10-20", "conversation": history}

    def handle(request):
        payload = json.loads(request.content)
        data = json.loads(payload["messages"][-1]["content"])
        assert data["conversation_history"] == history
        assert data["conversation_scope"] == {"total_messages": 2, "included_messages": 2}
        assert "conversation" not in data["assigned_records"]
        assert data["source_excerpts"] == ["यह वाली रिपोर्ट छोड़ दो"]
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent":"cancel"}'}}]})

    result = asyncio.run(Qwen(Settings(), transport=httpx.MockTransport(handle)).plan("यह वाली रिपोर्ट छोड़ दो", context, "hi-IN"))
    assert result.intent == "cancel"
    assert context["conversation"] == history  # No mutation of caller data.


def test_window_is_bounded_but_retains_whole_recent_exchanges():
    history = []
    for i in range(50):
        history.extend([{"role": "user", "text": f"Message {i}: " + "visit details " * 20},
                        {"role": "assistant", "text": f"Reply {i}: " + "read back details " * 20}])
    selected = conversation_window(history, budget=500)
    assert 0 < len(selected) < len(history)
    assert selected[0]["role"] == "user" and selected[-1] == history[-1]
    assert len(selected) % 2 == 0
    assert conversation_window(history[:2], budget=10000) == history[:2]
