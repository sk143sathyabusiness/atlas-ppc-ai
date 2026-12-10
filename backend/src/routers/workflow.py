from fastapi import APIRouter

from ..services import workflow

router = APIRouter(prefix="/workflow", tags=["workflow"])


@router.get("")
def get_tree() -> dict:
    return workflow.tree()
