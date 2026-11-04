"""Evaluate the configured Qwen endpoint against an isolated synthetic database.

This optional integration check excludes speech-provider requests.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers import SAMPLES


def run():
    with TemporaryDirectory(prefix="asha-live-") as folder:
        settings = Settings().model_copy(update={"database": Path(folder) / "evaluation.sqlite3", "llm_mode": "openai"})
        if not settings.llm_api_key:
            raise RuntimeError("Configure ASHA_LLM_API_KEY first.")
        client = TestClient(create_app(settings))
        variants = {
            "en-IN": "Which households are on my visit list for today?",
            "hi-IN": "आज की मेरी विजिट लिस्ट बताओ, किन घरों में जाना है?",
            "gu-IN": "આજની મારી મુલાકાતોની યાદી આપો, કયા ઘરે જવાનું છે?",
        }
        for language, question in variants.items():
            result = client.post("/sessions", json={"worker_id": "asha-01", "pin": settings.worker_pin, "language": language})
            result.raise_for_status()
            session = result.json()
            headers = {"Authorization": "Bearer " + session["token"]}
            base = f"/sessions/{session['session_id']}"

            def turn(text):
                response = client.post(base + "/turn", json={"text": text}, headers=headers)
                if response.status_code != 200:
                    raise RuntimeError(f"{language}: turn failed: {response.text}")
                return response.json()

            answer = turn(question)
            assert answer.get("tasks") and answer["tasks"][0]["id"] == "task-01", f"{language}: schedule failed: {answer}"
            print(language + ": free-form schedule OK", flush=True)

            draft = turn(SAMPLES[language]["report"])
            visit = draft["proposed"]["visit"]
            assert visit["bp_systolic"] == 130 and visit["bp_diastolic"] == 80 and visit["weight_kg"] == 58
            # This checks source grounding, not clinical correctness. A clinician-
            # adjudicated evaluation is needed to measure concern sensitivity.
            assert all(flag["evidence_quote"] in SAMPLES[language]["report"] for flag in visit["flags"])
            print(language + ": visit extraction OK", flush=True)

            corrected = turn(SAMPLES[language]["correction"])
            visit = corrected["proposed"]["visit"]
            assert visit["bp_systolic"] == 135 and visit["bp_diastolic"] == 85 and visit["weight_kg"] == 58
            assert corrected["revision"] == 2
            assert turn("confirm")["state"] == "confirmed"
            print(language + ": correction and confirmation OK", flush=True)

            history = turn(SAMPLES[language]["history"])
            assert history["visits"][0]["payload"]["bp_systolic"] == 135
            print(language + ": saved history lookup OK", flush=True)

            concern = turn(SAMPLES[language]["concern"])
            flags = concern["proposed"]["visit"]["flags"]
            assert flags and all(flag["evidence_quote"] in SAMPLES[language]["concern"] for flag in flags)
            assert turn("confirm")["state"] == "confirmed"
            print(language + ": reported worsening flagged with source evidence OK", flush=True)

        anm = client.post("/anm/sessions", json={"pin": settings.anm_pin}).json()
        overview = client.get(f"/anm/{anm['session_id']}/overview", headers={"Authorization": "Bearer " + anm["token"]}).json()
        assert len(overview["flags"]) >= 3
        print("ANM queue: confirmed concern reports available. Live workflow evaluation passed.", flush=True)


if __name__ == "__main__":
    run()
