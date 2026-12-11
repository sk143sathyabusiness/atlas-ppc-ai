"""Read-only production chat — deterministic JSON answers."""

from fastapi import APIRouter, HTTPException

from .. import settings
from ..schemas import AnswerIn, AnswerOut
from ..services import assistant

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/status")
def status() -> dict:
    return assistant.describe()


@router.post("/answer", response_model=AnswerOut)
def answer(payload: AnswerIn) -> AnswerOut:
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Ask a question first.")

    try:
        result = assistant.answer_question(question)
    except Exception as error:  # no data yet, or PostgREST unreachable
        raise HTTPException(
            status_code=503, detail=f"Production data is unavailable: {error}"
        ) from error

    return AnswerOut(**result)
