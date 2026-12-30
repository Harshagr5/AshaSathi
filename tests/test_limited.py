import pytest

from app.providers import ProviderError, SAMPLES
from tests.test_guided_history import setup, report, turn


async def unavailable(*args, **kwargs):
    raise ProviderError("simulated outage")


@pytest.mark.parametrize("language", list(SAMPLES))
def test_local_schedule_and_recovery(tmp_path, language):
    app, client, path, headers, planner = setup(tmp_path, report(), language=language)
    planner.turn_decision = unavailable
    result = turn(client, path, headers, SAMPLES[language]["schedule"])
    assert result["limited_mode"] and [t["id"] for t in result["tasks"]] == ["task-01"]
    assert turn(client, path, headers, "register new person")["state"] == "unavailable"
    assert client.get(path + "/draft", headers=headers).json() is None
    del planner.turn_decision
    assert turn(client, path, headers, "Start Reena visit")["state"] == "collecting"


def test_local_measurements_and_confirmation(tmp_path):
    app, client, path, headers, planner = setup(tmp_path, report(observations="All well"))
    say = lambda text: turn(client, path, headers, text)
    assert say("Reena, all well")["asked_field"] == "blood_pressure"
    planner.plan = unavailable
    assert say("BP 118/78")["asked_field"] == "weight_kg"
    assert say("59 kg")["state"] == "awaiting_confirmation"
    for text in ("yes but change to 60", "don't cancel", "confirm?", "cancel?"):
        assert say(text)["state"] in ("unavailable", "clarification")
    assert len(app.state.store.rows("SELECT * FROM visits")) == 1
    assert say("सही है")["state"] == "confirmed"
    assert len(app.state.store.rows("SELECT * FROM visits")) == 2
