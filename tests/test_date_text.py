import asyncio
import io
import json
import wave
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.date_text import natural_dates, spoken_date
from app.db import today
from app.main import create_app
from app.providers import Gnani, SAMPLES
from tests.test_workflow import login


@pytest.mark.parametrize("language,expected", [
    ("en-IN", "20 October 2027"),
    ("hi-IN", "20 अक्टूबर 2027"),
    ("gu-IN", "20 ઑક્ટોબર 2027"),
])
def test_dates_use_month_names_in_replies_and_tts(language, expected):
    assert spoken_date(date(2027, 10, 20), language) == expected
    assert natural_dates("2027/10/20; 2027-10-20.", language) == f"{expected}; {expected}."
    audio = io.BytesIO()
    with wave.open(audio, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(8000)
        target.writeframes(b"\x00\x00" * 80)
    sent = []
    def handle(request):
        sent.append(json.loads(request.content)["text"])
        return httpx.Response(200, content=audio.getvalue())
    provider = Gnani(Settings(gnani_api_key="test-key"), transport=httpx.MockTransport(handle))
    asyncio.run(provider.synthesize("2027/10/20", language))
    assert sent == [expected]


def test_dates_are_validated_and_measurements_unchanged():
    text = "BP 120/80, weight 58. 2027/02/29; 2027-13-20; 2027/10-20; X2027-10-20."
    assert natural_dates(text, "en-IN") == text
    assert natural_dates("On 2028-02-29", "en-IN") == "On 29 February 2028"
    assert natural_dates("2027-01-02 and 2027-12-31", "en-IN") == "2 January 2027 and 31 December 2027"


@pytest.mark.parametrize("language", ["en-IN", "hi-IN", "gu-IN"])
def test_schedule_and_draft_readback_natural_but_structured_dates_stay_iso(tmp_path, language):
    client = TestClient(create_app(Settings(database=tmp_path / "dates.sqlite3", llm_mode="fixture")))
    sid, headers = login(client, language)
    path = f"/sessions/{sid}/turn"
    schedule = client.post(path, headers=headers, json={"text": SAMPLES[language]["schedule"]}).json()
    assert schedule["date"] == str(today())
    assert spoken_date(today(), language) in schedule["text"]
    assert str(today()) not in schedule["text"]
    draft = client.post(path, headers=headers, json={"text": SAMPLES[language]["report"]}).json()
    assert draft["proposed"]["visit"]["visit_date"] == str(today())
    assert spoken_date(today(), language) in draft["text"]
    assert str(today()) not in draft["text"]
