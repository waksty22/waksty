"""Separate recipe API factory; no production server or provider imports."""
import secrets
from pathlib import Path
from typing import Callable
from urllib.parse import unquote
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from accelerated_runtime_guard import validate_runtime_environment
from accelerated_dialogue import respond
from accelerated_visual_recipe import UnusableSilhouette, recall_visual, silhouette, teach_visual

class Lesson(BaseModel):
    word: str = Field(min_length=1, max_length=100)
    meaning: str = Field(min_length=1, max_length=500)
    confirmed: bool = False

class Turn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    lesson: Lesson | None = None

def create_recipe_app(env: dict[str, str], assistant: Callable) -> FastAPI:
    workspace = validate_runtime_environment(env)
    token = env.get("CHAPPIE_API_TOKEN", "")
    if len(token) < 32:
        raise ValueError("Independent recipe token required")
    app = FastAPI(title="Chappie isolated recipe", docs_url=None, redoc_url=None, openapi_url=None)

    assets = Path(__file__).with_name("accelerated_recipe_ui")
    page_headers = {
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(self), microphone=(self), on-device-speech-recognition=(self), geolocation=()",
    }

    @app.get("/recipe")
    def recipe_page():
        return FileResponse(assets / "index.html", media_type="text/html", headers=page_headers)

    @app.get("/recipe/ui.js")
    def recipe_script():
        return FileResponse(assets / "ui.js", media_type="text/javascript", headers=page_headers)

    def require_recipe_token(authorization: str) -> None:
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(status_code=401, detail="Recipe authentication required")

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


    async def visual_frame(request: Request, width: int, height: int):
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(status_code=415, detail="Raw RGBA frame required")
        frame = bytearray()
        expected = width * height * 4
        async for chunk in request.stream():
            if len(frame) + len(chunk) > expected:
                raise HTTPException(status_code=413, detail="Frame exceeds expected size")
            frame.extend(chunk)
        if len(frame) != expected:
            raise HTTPException(status_code=422, detail="Incomplete frame")
        return await run_in_threadpool(silhouette, bytes(frame), width, height)

    @app.post("/recipe/camera/teach")
    async def teach_image(request: Request, width: int = Query(ge=8, le=96),
                          height: int = Query(ge=8, le=96), confirmed: bool = False,
                          x_recipe_object: str = Header(default="", max_length=480),
                          authorization: str = Header(default="")):
        require_recipe_token(authorization)
        if not confirmed:
            raise HTTPException(status_code=422, detail="Explicit visual confirmation required")
        try:
            label = unquote(x_recipe_object, errors="strict")
            mask = await visual_frame(request, width, height)
            return await run_in_threadpool(teach_visual, workspace, label, mask, confirmed=True)
        except UnusableSilhouette as exc:
            raise HTTPException(status_code=422, detail={"silhouette_reason": exc.reason}) from None
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid visual label") from None

    @app.post("/recipe/camera/recall")
    async def recall_image(request: Request, width: int = Query(ge=8, le=96),
                           height: int = Query(ge=8, le=96),
                           authorization: str = Header(default="")):
        require_recipe_token(authorization)
        try:
            mask = await visual_frame(request, width, height)
            return await run_in_threadpool(recall_visual, workspace, mask)
        except UnusableSilhouette as exc:
            raise HTTPException(status_code=422, detail={"silhouette_reason": exc.reason}) from None

    @app.post("/recipe/chat")
    def chat(turn: Turn, authorization: str = Header(default="")):
        require_recipe_token(authorization)
        if turn.lesson is not None and not turn.lesson.confirmed:
            raise HTTPException(status_code=422, detail="Explicit lesson confirmation required")
        lesson = (turn.lesson.word, turn.lesson.meaning) if turn.lesson else None
        try:
            return respond(workspace, turn.message, assistant, lesson=lesson)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid recipe turn") from None
    return app
