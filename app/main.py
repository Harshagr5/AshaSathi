import io
from contextlib import AsyncExitStack, asynccontextmanager
from time import perf_counter
import secrets
import wave
from pathlib import Path
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.db import Store
from app.priority import priority_reason
from app.models import ANMLogin, Confirm, Login, Review, Speech, TextTurn
from app.providers import Evon, Fixture, Gnani, LANGUAGES, ProviderError, ProviderHTTP, Qwen, SAMPLES
from app.service import Service, collection_question, mask_mobile_numbers


def create_app(settings=None, planner=None, gnani=None):
    settings = settings or Settings()
    store = Store(settings.database)
    planners = {"fixture": Fixture, "openai": Qwen, "evon": Evon}
    planner = planner or (Fixture() if settings.llm_mode == "fixture" else planners[settings.llm_mode](settings))
    service = Service(store, planner, settings.llm_mode)
    gnani = gnani or Gnani(settings)

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for provider in (planner, gnani):
                if isinstance(provider, ProviderHTTP):
                    await stack.enter_async_context(provider.connections())
            yield

    app = FastAPI(lifespan=lifespan, title="AshaSathi prototype", version="0.1.0", description=(
        "Synthetic data only. Worker-scoped records, confirmed visit entry, schedules, "
        "evidence-backed concern flags for ANM review, and Gnani STT/TTS adapters. "
        "Fixture mode uses exact examples, not a running LLM. Telephone carrier integration is a separate next step."))
    app.state.store = store
    app.state.service = service
    bearer = HTTPBearer()

    @app.exception_handler(ProviderError)
    async def provider_error(request, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    def auth(sid: str, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        session = store.authenticate(sid, credentials.credentials)
        if not session:
            raise HTTPException(401, "Invalid or expired session.")
        return session

    def worker(session=Depends(auth)):
        if session["role"] != "worker":
            raise HTTPException(403, "Worker session required.")
        return session

    def anm(session=Depends(auth)):
        if session["role"] != "anm":
            raise HTTPException(403, "ANM session required.")
        return session

    frontend = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    app.mount("/assets", StaticFiles(directory=frontend / "assets", check_dir=False), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/anm", include_in_schema=False)
    def index():
        return FileResponse(frontend / "index.html")

    @app.get("/asha", include_in_schema=False)
    def worker_index():
        html = (frontend / "index.html").read_text().replace('data-portal="anm"', 'data-portal="asha"')
        html = html.replace('<main id="main">', '<main id="main" hidden>')
        start = html.index('<section class="panel schedule-panel">')
        end = html.index('</section>', start) + len('</section>')
        schedule = html[start:end]
        html = html[:start] + html[end:]
        html = html.replace('<div class="overview-grid">', schedule + '<div class="overview-grid">', 1)
        return HTMLResponse(html.replace('<title>AshaSathi · Care, within reach</title>', '<title>AshaSathi · My area</title>'), headers={"Cache-Control": "no-store"})

    @app.get("/demo", include_in_schema=False)
    def demo():
        return FileResponse(frontend / "demo.html")

    @app.get("/phone", include_in_schema=False)
    def phone_index():
        engine = {"evon": "Gnani Evon 3.5", "openai": "Configured language model", "fixture": "Scripted examples"}
        html = (frontend / "assets" / "phone.html").read_text()
        return HTMLResponse(html.replace("{{planner}}", engine[settings.llm_mode]), headers={"Cache-Control": "no-store"})

    @app.get("/health", tags=["Setup"])
    def health():
        from app.db import today
        return {"name": "AshaSathi", "synthetic_data": True, "docs": "/docs", "llm_mode": settings.llm_mode,
                "speech_configured": bool(settings.gnani_api_key), "phone_bridge_connected": False, "today": str(today()),
                "llm_model": settings.evon_model if settings.llm_mode == "evon" else settings.llm_model if settings.llm_mode == "openai" else None,
                "stt_model": settings.stt_model, "tts_model": settings.tts_model,
                "natural_confirmation_fallback": True,
                "measurement_repeat_readback": True,
                "guided_reports": True, "dated_patient_history": True,
                "stt_language_mode": settings.stt_language_mode, "audio_turn_limit_seconds": 30}

    @app.get("/languages", tags=["Setup"])
    def languages():
        return LANGUAGES

    @app.get("/examples", tags=["Setup"])
    def examples():
        return {"fixture_mode": "Only exact example phrases are supported; connect Qwen for free speech.", "examples": SAMPLES}

    @app.get("/demo/workers", tags=["Setup"])
    def workers():
        return store.rows("SELECT * FROM workers ORDER BY id")

    @app.post("/sessions", tags=["Worker"])
    def login(body: Login):
        if not secrets.compare_digest(body.pin, settings.worker_pin) or not store.rows("SELECT id FROM workers WHERE id=?", (body.worker_id,)):
            raise HTTPException(401, "Invalid worker ID or PIN.")
        return store.session(body.worker_id, body.language)

    @app.get("/sessions/{sid}/records", tags=["Worker"])
    async def records(session=Depends(worker)):
        worker_id = session["worker_id"]
        return await service.localized_records({**store.context(worker_id),
                "worker": store.rows("SELECT id,name,village FROM workers WHERE id=?", (worker_id,))[0],
                "flags": store.rows("""SELECT f.*,p.name,p.household,w.village FROM flags f
                    JOIN patients p ON p.id=f.patient_id JOIN workers w ON w.id=f.worker_id
                    WHERE f.worker_id=? ORDER BY CASE WHEN f.status='pending' THEN 0 ELSE 1 END,f.rowid DESC""", (worker_id,))}, session["language"])

    @app.post("/sessions/{sid}/turn", tags=["Worker"])
    async def turn(body: TextTurn, session=Depends(worker)):
        return await service.turn(session, body.text)

    @app.get("/sessions/{sid}/draft", tags=["Worker"])
    def draft(session=Depends(worker)):
        import json
        result = service.pending(session["id"])
        if result:
            result["payload"] = json.loads(result["payload"])
            if result["stage"] == "collecting":
                result["prompt"] = result.get("prompt") or collection_question(result["asked_field"], session["language"])
        return result

    @app.get("/sessions/{sid}/patients/{patient_id}/visits", tags=["Worker"])
    async def worker_patient_visits(patient_id: str, session=Depends(worker)):
        import json
        if not store.rows("SELECT id FROM patients WHERE id=? AND worker_id=?", (patient_id, session["worker_id"])):
            raise HTTPException(404, "Person not found in your area.")
        rows = store.rows("""SELECT * FROM visits WHERE patient_id=? AND worker_id=?
            ORDER BY json_extract(payload,'$.visit_date') DESC,created DESC""", (patient_id, session["worker_id"]))
        for row in rows:
            row["payload"] = await service.localized_visit(json.loads(row["payload"]), session["language"])
        return rows

    @app.get("/sessions/{sid}/conversation", tags=["Worker"])
    def conversation(session=Depends(worker)):
        return store.conversation(session["id"])

    @app.post("/sessions/{sid}/drafts/{draft_id}/confirm", tags=["Worker"])
    def confirm(draft_id: str, body: Confirm, session=Depends(worker)):
        result = service.confirm(session, draft_id, body.revision)
        store.record_exchange(session["id"], "Confirm & save (button)", result)
        return result

    @app.post("/sessions/{sid}/audio", tags=["Gnani speech"])
    async def audio(response: Response, file: UploadFile = File(...), session=Depends(worker)):
        data = await file.read(10*1024*1024+1)
        await file.close()
        if len(data) > 10*1024*1024:
            raise HTTPException(413, "Maximum audio upload is 10 MiB.")
        try:
            with wave.open(io.BytesIO(data), "rb") as wav:
                if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getframerate() not in (8000,16000,22050,24000,44100,48000):
                    raise ValueError("format")
                if not 0 < wav.getnframes()/wav.getframerate() <= 30:
                    raise ValueError("duration")
                if len(wav.readframes(wav.getnframes())) != wav.getnframes()*2:
                    raise ValueError("truncated")
        except (wave.Error, EOFError, ValueError) as exc:
            raise HTTPException(422, "Use mono 16-bit PCM WAV audio, longer than 0 and no more than 30 seconds.") from exc
        started = perf_counter()
        if hasattr(gnani, "recognize"):
            speech = await gnani.recognize(data, "turn.wav", session["language"])
        else:
            speech = {"transcript": await gnani.transcribe(data, "turn.wav", session["language"])}
        recognized = perf_counter()
        timing = f"stt;dur={(recognized-started)*1000:.1f}"
        response.headers["Server-Timing"] = timing
        response.headers["Cache-Control"] = "no-store"
        transcript = mask_mobile_numbers(speech["transcript"])
        if speech.get("truncated") or not transcript.strip():
            return {"transcript": "", "speech": {k:v for k,v in speech.items() if k!="transcript"},
                    **service.speech_retry(session, speech.get("truncated", False))}
        result = await service.turn(session, transcript)
        response.headers["Server-Timing"] = timing + f", turn;dur={(perf_counter()-recognized)*1000:.1f}"
        return {"transcript": transcript, "speech": {k:v for k,v in speech.items() if k!="transcript"}, **result}

    # Only fixed prompts can be reused. No patient or arbitrary user audio is cached.
    prompts = {(lang, collection_question(field, lang)) for lang in LANGUAGES for field in (
        "observations", "blood_pressure", "repeat_bp", "bp_systolic", "bp_diastolic", "weight_kg")}
    prompt_audio = {}

    @app.post("/sessions/{sid}/speech", tags=["Gnani speech"])
    async def speech(body: Speech, session=Depends(worker)):
        start = perf_counter()
        key = (session["language"], body.text)
        hit = key in prompt_audio
        if hit:
            data = prompt_audio[key]
        else:
            text, = await service.localize_values([body.text], session["language"])
            data = await gnani.synthesize(text, session["language"])
            if key in prompts and len(data) <= 1_000_000:
                prompt_audio[key] = data
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-store",
            "Server-Timing": f"speech;dur={(perf_counter()-start)*1000:.1f}",
            "X-Prompt-Cache": "hit" if hit else "miss"})

    @app.post("/anm/sessions", tags=["ANM"])
    def anm_login(body: ANMLogin):
        if not secrets.compare_digest(body.pin, settings.anm_pin):
            raise HTTPException(401, "Invalid ANM PIN.")
        return store.session(None, "en-IN", role="anm")

    @app.get("/anm/{sid}/overview", tags=["ANM"])
    def overview(session=Depends(anm)):
        flags = store.rows("""SELECT f.*,p.name,p.household,w.village,v.created AS reported_at,
                    (SELECT json_extract(j.value,'$.signal') FROM json_each(v.payload,'$.flags') j
                     WHERE json_extract(j.value,'$.evidence_quote')=f.evidence_quote
                     AND json_extract(j.value,'$.reason')=f.reason LIMIT 1) AS signal,
                    json_extract(v.payload,'$.visit_date') AS visit_date,
                    json_extract(v.payload,'$.visit_type') AS visit_type
                    FROM flags f JOIN patients p ON p.id=f.patient_id JOIN workers w ON w.id=f.worker_id
                    JOIN visits v ON v.id=f.visit_id AND v.patient_id=f.patient_id AND v.worker_id=f.worker_id
                    ORDER BY v.created DESC, f.id""")
        for flag in flags:
            signal = flag.pop("signal")
            flag["priority_reason"] = (priority_reason(flag["evidence_quote"], signal)
                                       if flag["status"] != "reviewed" else None)
        flags.sort(key=lambda f: not f["priority_reason"])
        return {"synthetic_data": True, "workers": workers(),
                "patients": store.rows("""SELECT p.id,p.worker_id,p.name,p.household,p.category,
                    r.life_stage,r.birth_date,r.gestational_weeks,r.recorded_on
                    FROM patients p LEFT JOIN patient_profiles r ON r.patient_id=p.id ORDER BY p.worker_id,p.id"""),
                "flags": flags,
                "tasks": store.rows("SELECT * FROM tasks ORDER BY due_date"),
                "visits": store.rows("SELECT * FROM visits ORDER BY created DESC LIMIT 100")}

    @app.get("/anm/{sid}/patients/{patient_id}/visits", tags=["ANM"])
    def patient_visits(patient_id: str, session=Depends(anm)):
        if not store.rows('SELECT id FROM patients WHERE id=?', (patient_id,)):
            raise HTTPException(404, 'Person not found.')
        return store.rows("""SELECT * FROM visits WHERE patient_id=?
            ORDER BY json_extract(payload,'$.visit_date') DESC,created DESC""", (patient_id,))

    @app.post("/anm/{sid}/flags/{flag_id}/review", tags=["ANM"])
    def review(flag_id: str, body: Review, session=Depends(anm)):
        with store.connect() as db:
            count = db.execute("UPDATE flags SET status=?,review_note=? WHERE id=?", (body.status, body.note, flag_id)).rowcount
            if not count:
                raise HTTPException(404, "Flag not found.")
        return {"flag_id": flag_id, "status": body.status, "note": body.note}

    return app


app = create_app()
