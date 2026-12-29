import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import quiz_sessions as sessions
import quiz_store as store
from note_tools import list_notes
from quiz_engine import generate, grade, note_for
from quiz_sessions import QuizError
from retrieval import ranked_search

WEB = Path(__file__).with_name("web")
logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app):
    mode = os.getenv("QUIZ_MODE", "deepseek")
    if mode not in ("offline", "deepseek"):
        raise RuntimeError("QUIZ_MODE must be offline or deepseek")
    app.state.mode = mode
    store.initialize()
    yield


app = FastAPI(title="笔记复习助手", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/static", StaticFiles(directory=WEB / "assets"), name="static")


@app.middleware("http")
async def observe(request: Request, call_next):
    start = time.monotonic()
    request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    route = request.scope.get("route")
    logger.info(
        "request=%s route=%s status=%s ms=%d replay=%s",
        request_id,
        getattr(route, "path", "-"),
        response.status_code,
        (time.monotonic() - start) * 1000,
        response.headers.get("X-Quiz-Replayed", "-"),
    )
    return response


@app.exception_handler(QuizError)
async def quiz_error(request, exc):
    headers = {"Retry-After": "2"} if exc.code in ("busy", "capacity") else {}
    return JSONResponse(
        {"detail": str(exc), "code": exc.code}, status_code=exc.status, headers=headers
    )


@app.exception_handler(sqlite3.Error)
async def store_error(request, exc):
    logger.error("storage failure: %s", type(exc).__name__)
    return JSONResponse({"detail": "本地存储暂不可用，请稍后重试。"}, status_code=503)


class QuizRequest(BaseModel):
    filename: str = Field(max_length=255)


class QuizAnswerRequest(BaseModel):
    quiz_id: str = Field(max_length=64)
    user_answer: str = Field(max_length=4000)


class TopicQuizRequest(BaseModel):
    topic: str = Field(max_length=120)


def required(value):
    if not value.strip():
        raise QuizError(400, "empty", "输入不能为空")
    return value.strip()


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(WEB / "index.html")


@app.get("/health/ready")
def ready():
    with store.database() as db:
        db.execute("SELECT 1 FROM sessions LIMIT 1")
    get_notes()
    return {"status": "ready", "mode": app.state.mode}


@app.get("/notes")
def get_notes():
    try:
        return {**list_notes(), "mode": app.state.mode}
    except ValueError as exc:
        raise QuizError(503, "library", "请检查本地笔记目录。") from exc


@app.get("/notes/search")
def search(q: str):
    term = required(q)
    if len(term) > 120:
        raise QuizError(422, "too_long", "搜索词不能超过 120 个字符")
    try:
        return ranked_search(term)
    except ValueError as exc:
        raise QuizError(503, "library", "请检查本地笔记目录。") from exc


@app.get("/notes/content")
def preview(filename: str):
    return note_for(filename)


@app.get("/quiz/latest")
def get_latest_quiz():
    return {"record": store.latest()}


@app.post("/quiz/generate")
def generate_quiz(request: QuizRequest):
    return generate(app.state.mode, filename=required(request.filename))


@app.post("/quiz/generate-by-topic")
def generate_topic_quiz(request: TopicQuizRequest):
    return generate(app.state.mode, topic=required(request.topic))


@app.post("/quiz/answer")
def answer_quiz(request: QuizAnswerRequest):
    quiz_id, answer = required(request.quiz_id), required(request.user_answer)
    session = sessions.claim(quiz_id, answer)
    if session["response"]:
        return JSONResponse(json.loads(session["response"]), headers={"X-Quiz-Replayed": "true"})
    committed = False
    try:
        if session["mode"] != app.state.mode:
            raise QuizError(409, "mode_changed", "服务模式已经切换，请重新出题。")
        result = grade(session, answer)
        result["quiz_id"] = quiz_id
        if not result["insufficient"]:
            sessions.complete(session, answer, result)
            committed = True
        return JSONResponse(result, headers={"X-Quiz-Replayed": "false"})
    finally:
        if not committed:
            sessions.release(session)
