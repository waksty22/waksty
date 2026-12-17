"""Separate recipe API factory; no production server or provider imports."""
import secrets
from pathlib import Path
from typing import Callable
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from accelerated_runtime_guard import validate_runtime_environment
from accelerated_dialogue import respond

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
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }

    @app.get("/recipe")
    def recipe_page():
        return FileResponse(assets / "index.html", media_type="text/html", headers=page_headers)

    @app.get("/recipe/ui.js")
    def recipe_script():
        return FileResponse(assets / "ui.js", media_type="text/javascript", headers=page_headers)

    @app.post("/recipe/chat")
    def chat(turn: Turn, authorization: str = Header(default="")):
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(status_code=401, detail="Recipe authentication required")
        if turn.lesson is not None and not turn.lesson.confirmed:
            raise HTTPException(status_code=422, detail="Explicit lesson confirmation required")
        lesson = (turn.lesson.word, turn.lesson.meaning) if turn.lesson else None
        try:
            return respond(workspace, turn.message, assistant, lesson=lesson)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid recipe turn") from None
    return app
