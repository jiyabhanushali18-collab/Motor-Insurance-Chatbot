from pathlib import Path
from typing import Dict, List, Literal, Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .ai_engine import (
    AVAILABLE_MODELS,
    AIEngineError,
    answer_question,
    get_engine_config,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="MotorCare AI API",
    description="Backend API for MotorCare AI – Your Intelligent Motor Insurance Assistant",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Optional in-memory conversation store keyed by session_id
_SESSION_HISTORIES: Dict[str, List[dict]] = {}


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=10000)


class ChatRequest(BaseModel):
    question: str = Field(..., max_length=2000)
    history: List[HistoryMessage] = Field(default_factory=list)
    session_id: Optional[str] = Field(default=None, max_length=100)
    model: Optional[str] = Field(default=None, max_length=100)
    max_output_tokens: Optional[int] = Field(default=None, ge=128, le=4096)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.0)

    @field_validator("question")
    @classmethod
    def validate_non_empty_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Please enter a non-empty question.")
        return cleaned

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned not in AVAILABLE_MODELS and not cleaned.startswith("gemini-"):
            raise ValueError(
                f"Unsupported model '{cleaned}'. Allowed models: {', '.join(AVAILABLE_MODELS)}"
            )
        return cleaned


class SourceReference(BaseModel):
    chunk_id: int
    content: str
    score: float
    section_number: Optional[str] = None
    section_title: Optional[str] = None
    is_continuation: bool = False


class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceReference]
    model: str
    is_unavailable: bool
    resolved_query: str
    session_id: str


@app.exception_handler(AIEngineError)
async def ai_engine_error_handler(_request: Request, exc: AIEngineError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.message,
            "error_code": exc.error_code,
        },
    )


@app.get("/api/health")
def health_check():
    config = get_engine_config()
    return {
        "status": "ok" if config["gemini_configured"] else "degraded",
        "app": "MotorCare AI",
        "tagline": "Your Intelligent Motor Insurance Assistant",
        **config,
    }


@app.get("/api/config")
def read_config():
    return get_engine_config()


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest):
    session_id = payload.session_id or str(uuid4())

    # Prefer explicit history from client; fall back to stored session history
    if payload.history:
        history_dicts = [
            {"role": msg.role, "content": msg.content}
            for msg in payload.history
        ]
    else:
        history_dicts = list(_SESSION_HISTORIES.get(session_id, []))

    try:
        result = answer_question(
            question=payload.question,
            history=history_dicts,
            model=payload.model,
            max_output_tokens=payload.max_output_tokens,
            temperature=payload.temperature,
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    # Update server-side session history snapshot
    updated_history = history_dicts + [
        {"role": "user", "content": payload.question},
        {"role": "assistant", "content": result["answer"]},
    ]
    _SESSION_HISTORIES[session_id] = updated_history[-20:]

    return ChatResponse(
        answer=result["answer"],
        sources=[SourceReference(**src) for src in result["sources"]],
        model=result["model"],
        is_unavailable=result["is_unavailable"],
        resolved_query=result["resolved_query"],
        session_id=session_id,
    )


@app.get("/api/history/{session_id}")
def get_history(session_id: str):
    return {
        "session_id": session_id,
        "messages": _SESSION_HISTORIES.get(session_id, []),
    }


@app.delete("/api/history/{session_id}")
def clear_history(session_id: str):
    _SESSION_HISTORIES.pop(session_id, None)
    return {"status": "cleared", "session_id": session_id}


# Serve frontend assets when available (supports single-command and split serving)
if FRONTEND_DIR.exists():
    @app.get("/")
    def serve_index():
        index_file = FRONTEND_DIR / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return JSONResponse({"message": "MotorCare AI API is running."})

    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend")
