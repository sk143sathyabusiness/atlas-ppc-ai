"""Read-only production chat. The browser streams plain text."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from .. import settings
from ..schemas import ChatIn
from ..services import assistant

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/status")
def status() -> dict:
    return assistant.describe()


@router.post("/chat")
def chat(payload: ChatIn) -> StreamingResponse:
    if not settings.assistant_enabled():
        raise HTTPException(
            status_code=503,
            detail="The assistant is not configured. Set OPENROUTER_API_KEY on the backend.",
        )
    messages = [
        {"role": message.role, "content": message.content.strip()}
        for message in payload.messages[-8:]
    ]
    question = next(
        (message["content"] for message in reversed(messages) if message["role"] == "user"),
        "",
    )
    if not question:
        raise HTTPException(status_code=422, detail="Ask a question first.")

    try:
        context = assistant.build_context(question)
    except Exception as error:  # no data yet, or PostgREST unreachable
        raise HTTPException(
            status_code=503, detail=f"Production data is unavailable: {error}"
        ) from error

    def generate():
        try:
            yield from assistant.stream_reply(messages, context)
        except assistant.AssistantError as error:
            yield f"\n\n[assistant] {error}"

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
