"""Separate recipe API factory; no production server or provider imports."""
import asyncio
from time import perf_counter
from accelerated_validation import register_validation
from accelerated_tones import register_tones
import base64
import binascii
import secrets
from threading import Lock
from uuid import UUID
import accelerated_brain as brain
from accelerated_stream import register_stream
from pathlib import Path
from typing import Callable
from urllib.parse import unquote
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, StrictBool
from starlette.concurrency import run_in_threadpool
from accelerated_runtime_guard import validate_runtime_environment
from accelerated_dialogue import respond
from accelerated_dialogue_context import personal_context
from accelerated_live_turn import MAX_INPUT, wav_bytes
from accelerated_visual_recipe import forget_view, UnusableSilhouette, recall_visual, recall_scene, separated_views, perceive, teach_visual, teach_visual_views

class Lesson(BaseModel):
    word: str = Field(min_length=1, max_length=100)
    meaning: str = Field(min_length=1, max_length=500)
    confirmed: StrictBool = False

class CausalObservation(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    event: str = Field(min_length=1, max_length=160)
    outcome: str = Field(min_length=1, max_length=160)
    confirmed: StrictBool


class Turn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    lesson: Lesson | None = None
    request_id: UUID | None = None
    previous: str | None = Field(default=None, max_length=500)
    use_assistance: StrictBool = False
    local_speech: StrictBool = False
    teach_message: StrictBool = False
    immediate: StrictBool = False
    visual: StrictBool = False
    motion_start: str | None = Field(default=None, max_length=196612)
    preview_frame: str | None = Field(default=None, max_length=196612)

def create_recipe_app(env: dict[str, str], assistant: Callable, *, live_turn=None, live_turn_limit: int | None = 1, stream=None, text_provider=None, text_limit=1, identity=False, version=None, hosted=False) -> FastAPI:
    if ((live_turn_limit is None and (not stream or live_turn))
            or (live_turn_limit is not None and not 1 <= live_turn_limit <= 5)
            or not 1 <= text_limit <= 5):
        raise ValueError('Live limit must be between 1 and 5 turns')
    live_lock = asyncio.Lock()
    live_remaining = live_turn_limit if live_turn or stream else 0
    text_calls = set()
    text_lock = Lock()

    def spend():
        nonlocal live_remaining
        if live_remaining is None:
            return
        if live_remaining <= 0:
            raise ValueError("No remaining turn")
        live_remaining -= 1
    workspace = validate_runtime_environment(env)
    token = env.get("CHAPPIE_API_TOKEN", "")
    if len(token) < 32:
        raise ValueError("Independent recipe token required")
    app = FastAPI(title="Chappie isolated recipe", docs_url=None, redoc_url=None, openapi_url=None)

    assets = Path(__file__).with_name("accelerated_recipe_ui")
    page_headers = {
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; worker-src 'self'; connect-src 'self'; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(self), microphone=(self), on-device-speech-recognition=(self), geolocation=()",
    }

    register_stream(app, workspace, token, stream, live_lock, lambda: live_remaining, spend)

    @app.middleware("http")
    async def private_responses(request, call_next):
        started = perf_counter()
        response = await call_next(request)
        if request.url.path == "/recipe/chat":
            response.headers["Server-Timing"] = f"chat;dur={(perf_counter()-started)*1000:.1f}"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/recipe/style.css")
    def style():
        return FileResponse(assets / "style.css", media_type="text/css", headers=page_headers)

    @app.get("/recipe/avatar.png")
    def avatar():
        return FileResponse(assets.parents[1] / "static" / "chappie-hero.png", headers=page_headers)

    @app.get("/recipe/stream.js")
    def stream_js():
        return FileResponse(assets / "stream.js", media_type="text/javascript", headers=page_headers)

    @app.get("/recipe/live-audio-vad.js")
    def activity():
        return FileResponse(assets.parents[1] / "static/js/live-audio-vad.js", media_type="text/javascript", headers=page_headers)

    @app.get("/")
    @app.get("/recipe")
    def recipe_page():
        return FileResponse(assets / "index.html", media_type="text/html", headers=page_headers)

    @app.get("/recipe/ui.js")
    def recipe_script():
        return FileResponse(assets / "ui.js", media_type="text/javascript", headers=page_headers)

    def require_recipe_token(authorization: str) -> None:
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(status_code=401, detail="Recipe authentication required")

    from accelerated_archive import register_archive
    register_archive(app, require_recipe_token, workspace, brain.database)
    register_tones(app, require_recipe_token, workspace, brain.database, brain.OWNER)
    register_validation(app, require_recipe_token, workspace, version=version, hosted=hosted,
                        live=bool(stream), identity=identity)
    if identity:
        from accelerated_identity import register_identity
        register_identity(app, require_recipe_token)
        if not hosted:
            from accelerated_vault import register_vault
            register_vault(app, require_recipe_token, workspace)

    @app.post("/recipe/camera/check")
    async def check_frame(request: Request, width: int = Query(ge=1, le=320),
                          height: int = Query(ge=1, le=320),
                          authorization: str = Header(default="")):
        """Acknowledge one raw RGBA frame without saving or interpreting it."""
        require_recipe_token(authorization)
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(status_code=415, detail="Raw RGBA frame required")
        expected_bytes = width * height * 4
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > expected_bytes:
                raise HTTPException(status_code=413, detail="Frame exceeds expected size")
        if size != expected_bytes:
            raise HTTPException(status_code=422, detail="Incomplete frame")
        return {"received": True, "width": width, "height": height,
                "bytes_received": size, "analyzed": False, "learned": False}


    async def read_visual_frames(request: Request, width: int, height: int, views: int = 1):
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(status_code=415, detail="Raw RGBA frame required")
        frame = bytearray()
        expected = width * height * 4 * views
        async for chunk in request.stream():
            if len(frame) + len(chunk) > expected:
                raise HTTPException(status_code=413, detail="Frame exceeds expected size")
            frame.extend(chunk)
        if len(frame) != expected:
            raise HTTPException(status_code=422, detail="Incomplete frame")
        size = width * height * 4
        return [bytes(frame[i:i+size]) for i in range(0,expected,size)]

    async def visual_frame(request: Request, width: int, height: int):
        frames = await read_visual_frames(request, width, height)
        return await run_in_threadpool(perceive, frames[0], width, height)

    @app.post("/recipe/camera/inspect")
    async def inspect_image(request: Request, width: int = Query(ge=8, le=192),
                            height: int = Query(ge=8, le=192), authorization: str = Header(default="")):
        require_recipe_token(authorization)
        try:
            mask, _ = await visual_frame(request, width, height)
        except UnusableSilhouette as exc:
            raise HTTPException(422, detail={"silhouette_reason": exc.reason}) from None
        return {"analyzed": True, "learned": False,
                "percent": round(100 * sum(row.count("1") for row in mask)/(len(mask)*len(mask[0])), 1)}

    @app.post("/recipe/camera/teach")
    async def teach_image(request: Request, width: int = Query(ge=8, le=192),
                          height: int = Query(ge=8, le=192), confirmed: bool = False,
                          views: int = Query(default=1, ge=1, le=4),
                          x_recipe_object: str = Header(default="", max_length=480),
                          authorization: str = Header(default="")):
        require_recipe_token(authorization)
        if not confirmed:
            raise HTTPException(status_code=422, detail="Explicit visual confirmation required")
        try:
            label = unquote(x_recipe_object, errors="strict")
            if views > 1:
                frames = await read_visual_frames(request,width,height,views)
                return await run_in_threadpool(teach_visual_views, workspace,label,frames,width,height,confirmed=True)
            mask, surface = await visual_frame(request, width, height)
            return await run_in_threadpool(teach_visual, workspace, label, mask, confirmed=True, surface=surface)
        except UnusableSilhouette as exc:
            raise HTTPException(status_code=422, detail={"silhouette_reason": exc.reason}) from None
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid visual label") from None

    @app.post("/recipe/camera/recall")
    async def recall_image(request: Request, width: int = Query(ge=8, le=192),
                           height: int = Query(ge=8, le=192),
                           scene: bool = False, authorization: str = Header(default="")):
        require_recipe_token(authorization)
        frame, = await read_visual_frames(request, width, height)
        try:
            mask, surface = await run_in_threadpool(perceive, frame, width, height)
            return await run_in_threadpool(recall_visual, workspace, mask, surface)
        except UnusableSilhouette as exc:
            if scene and exc.reason == "multiple_shapes":
                views = await run_in_threadpool(separated_views, frame, width, height)
                if views:
                    return await run_in_threadpool(recall_scene, workspace, views, frame, width, height)
            raise HTTPException(status_code=422, detail={"silhouette_reason": exc.reason}) from None


    @app.get("/recipe/live/worklet.js")
    def live_worklet():
        return FileResponse(assets / "live-worklet.js", media_type="text/javascript", headers=page_headers)

    @app.get("/recipe/live/status")
    def live_status(authorization: str = Header(default="")):
        require_recipe_token(authorization)
        return {"enabled": live_turn is not None, "remaining": live_remaining}

    async def watch_disconnect(request: Request):
        while (await request.receive())["type"] != "http.disconnect":
            pass

    @app.post("/recipe/live/turn")
    async def live_audio(request: Request, authorization: str = Header(default=""),
                         x_recipe_live: str = Header(default="")):
        nonlocal live_remaining
        require_recipe_token(authorization)
        if live_turn is None:
            raise HTTPException(status_code=503, detail="Live disabled")
        if x_recipe_live != "confirmed":
            raise HTTPException(status_code=403, detail="Explicit Live consent required")
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(status_code=415, detail="16 kHz PCM required")
        raw = bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > MAX_INPUT:
                        raise HTTPException(status_code=413, detail="Live input exceeds six seconds")
                    raw.extend(chunk)
        except TimeoutError:
            raise HTTPException(status_code=408, detail="Live audio upload expired") from None
        if len(raw) < 3200 or len(raw) % 2:
            raise HTTPException(status_code=422, detail="Invalid PCM sample")
        if live_lock.locked():
            raise HTTPException(status_code=409, detail="Another Live turn is active")
        async with live_lock:
            if live_remaining <= 0:
                raise HTTPException(status_code=429, detail="Local Live turn cap reached")
            spend()
            async def answer():
                if getattr(live_turn, "brain_directed", False):
                    return wav_bytes(await live_turn(bytes(raw), workspace))
                context = await run_in_threadpool(personal_context, workspace)
                return wav_bytes(await live_turn(bytes(raw), context))

            task = asyncio.create_task(answer())
            disconnected = asyncio.create_task(watch_disconnect(request))
            try:
                async with asyncio.timeout(18):
                    done, _ = await asyncio.wait((task, disconnected), return_when=asyncio.FIRST_COMPLETED)
                    if disconnected in done:
                        raise HTTPException(status_code=499, detail="Live cancelled")
                    audio = task.result()
                return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})
            except HTTPException:
                raise
            except TimeoutError:
                raise HTTPException(status_code=504, detail="Live timed out; text is still available") from None
            except Exception:
                raise HTTPException(status_code=502, detail="Live unavailable; text is still available") from None
            finally:
                task.cancel()
                disconnected.cancel()
                await asyncio.gather(task, disconnected, return_exceptions=True)

    @app.get("/recipe/disposition")
    def disposition(authorization: str = Header(default="")):
        require_recipe_token(authorization)
        return brain.disposition(workspace)

    @app.post("/recipe/observation")
    def observation(data: CausalObservation, authorization: str = Header(default="")):
        require_recipe_token(authorization)
        if not data.confirmed:
            raise HTTPException(422, "Accord requis")
        brain.submit_observation(workspace, data.event, data.outcome)
        return brain.disposition(workspace)

    @app.get("/recipe/voice-receipt/{turn_id}")
    def receipt(turn_id: str, authorization: str = Header(default="")):
        """A missing receipt is inconclusive while a commit is in flight."""
        require_recipe_token(authorization)
        if len(turn_id) == 32 and all(c in "0123456789abcdef" for c in turn_id):
            with brain.database(workspace) as db:
                row = db.execute("""
                    SELECT c.content,t.learned FROM recipe_turns t
                    JOIN conversations c ON c.id=t.last_id
                    WHERE t.request_id=? AND t.channel='voice'
                    AND c.role='assistant' AND c.user_id=?""",(turn_id,brain.OWNER)).fetchone()
            if row:
                return {"turn_id":turn_id, "reply":row[0], "learned":bool(row[1])}
        raise HTTPException(404, "Aucun échange vocal confirmé.")

    @app.get("/recipe/history")
    def load(authorization: str = Header(default=""), before: int | None = Query(None, ge=1, le=2**63-1)):
        require_recipe_token(authorization)
        return {"messages": brain.history(workspace, before),
                **({"private_profiles": True} if identity and not hosted else {}),
                "identity":identity, "continuous": bool(stream), "live_remaining":live_remaining,
                "one_turn": bool(live_turn), "assisted_remaining":text_limit-len(text_calls) if text_provider else 0}

    @app.get("/recipe/knowledge")
    def knowledge(authorization: str = Header(default=""), query: str = Query("",max_length=100)):
        require_recipe_token(authorization)
        return brain.knowledge(workspace, query)

    @app.post("/recipe/camera/forget")
    def forget_camera_view(authorization: str = Header(default=""),
                           x_recipe_forget: str = Header(default="",pattern="^[a-f0-9]{32}$"),
                           confirmed: bool = False):
        require_recipe_token(authorization)
        if not confirmed or not x_recipe_forget:
            raise HTTPException(422,"Confirme la vue à retirer.")
        with brain.database(workspace) as db:
            return {"removed":forget_view(db,x_recipe_forget)}

    @app.post("/recipe/chat")
    def chat(turn: Turn, authorization: str = Header(default="")):
        require_recipe_token(authorization)
        if turn.lesson is not None and not turn.lesson.confirmed:
            raise HTTPException(status_code=422, detail="Explicit lesson confirmation required")
        lesson = (turn.lesson.word, turn.lesson.meaning) if turn.lesson else None
        try:
            if turn.immediate and (turn.local_speech or turn.use_assistance or turn.teach_message
                                   or lesson or not turn.request_id):
                raise ValueError("Immediate learning is restricted to direct conversation")
            if (turn.preview_frame is not None or turn.motion_start is not None) and not turn.visual:
                raise ValueError("A frame must be intentionally attached")
            if turn.visual:
                if not turn.request_id or lesson or turn.previous is not None or turn.local_speech or turn.use_assistance or turn.teach_message:
                    raise ValueError("Visual chat is local and requires its own turn")
                def decode_frame(encoded):
                    if encoded is None:
                        return None
                    try:
                        frame = base64.b64decode(encoded, validate=True)
                    except (binascii.Error, ValueError):
                        raise ValueError("Invalid preview frame") from None
                    if (len(frame) < 2 or not (8 <= frame[0] <= 192 and 8 <= frame[1] <= 192)
                            or len(frame) != 2 + frame[0] * frame[1] * 4):
                        raise ValueError("Invalid preview frame")
                    return frame
                frame = decode_frame(turn.preview_frame)
                earlier = decode_frame(turn.motion_start)
                if earlier is not None:
                    from learning.conversation_intents import visual_target
                    target=visual_target(turn.message)
                    if not target or target.kind not in {"hand","motion"} or not frame or earlier[:2]!=frame[:2]:
                        raise ValueError("Invalid motion reference")
                return brain.decide_live(
                    workspace, str(turn.request_id), turn.message, True, frame, True,
                    written_visual=True, previous_frame=earlier, immediate=turn.immediate,
                )
            if turn.local_speech and (not turn.request_id or lesson or turn.use_assistance):
                raise ValueError("Local speech requires an independent unassisted turn")
            if turn.previous is not None and not lesson:
                raise ValueError("Correction requires confirmation")
            if turn.request_id is None:
                if turn.previous is not None or turn.use_assistance or turn.teach_message:
                    raise ValueError("Missing id")
                return respond(workspace, turn.message, assistant, lesson=lesson)
            key = str(turn.request_id)

            def assist(message, ctx):
                with text_lock:
                    if not text_provider or len(text_calls) >= text_limit or key in text_calls:
                        raise HTTPException(429, "Assistance indisponible")
                    text_calls.add(key)
                try:
                    return text_provider(message, ctx)
                except Exception:
                    raise HTTPException(502, "Assistance indisponible") from None

            return brain.converse(workspace, key, turn.message, lesson=lesson, previous=turn.previous,
                                  assistant=assist if turn.use_assistance and not lesson else None,
                                  local_speech=turn.local_speech, teach_message=turn.teach_message, immediate=turn.immediate)
        except brain.Conflict:
            raise HTTPException(409, "Relire la mémoire avant de corriger") from None
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid recipe turn") from None
    return app
