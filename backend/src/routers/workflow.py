from fastapi import APIRouter, HTTPException, Query

from ..services import workflow

router = APIRouter(prefix="/workflow", tags=["workflow"])


@router.get("")
def get_tree() -> dict:
    return workflow.tree()


@router.get("/pos")
def get_positions(stage: str = Query(default="all")) -> dict:
    try:
        return workflow.pos(stage)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
