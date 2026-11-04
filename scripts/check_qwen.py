"""Check the configured private model endpoint without logging credentials."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from app.config import Settings
from app.db import Store
from app.providers import Qwen, ProviderError


async def main():
    settings = Settings()
    if not settings.llm_api_key:
        print("Add your GPU API key to ASHA_LLM_API_KEY in the local .env first.")
        return 1
    headers = {"Authorization": "Bearer " + settings.llm_api_key}
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=20) as client:
            response = await client.get(settings.llm_base_url.rstrip("/") + "/models", headers=headers)
            response.raise_for_status()
            models = [model["id"] for model in response.json()["data"]]
            if settings.llm_model not in models:
                print("Configured served model was not found. Available model names:", models)
                return 1
        print("Authenticated model API: OK")
        store = Store(settings.database)
        planner = Qwen(settings)
        for language, question in [
            ("en-IN", "Who do I need to visit today?"),
            ("hi-IN", "आज मुझे किसके घर जाना है?"),
            ("gu-IN", "આજે મારે કોના ઘરે જવાનું છે?"),
        ]:
            plan = await planner.plan(question, store.context("asha-01"), language)
            if plan.intent != "schedule":
                print(f"{language}: received {plan.intent}; schedule interpretation needs adjustment.")
                return 1
            print(f"{language}: valid schedule plan received")
        print("Qwen connection and three-language schedule parsing verified; no records changed.")
        return 0
    except (httpx.HTTPError, ProviderError, ValueError, KeyError, TypeError):
        print("Connection test failed. Check the SSH tunnel, API key, model name, and model-server logs.")
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
