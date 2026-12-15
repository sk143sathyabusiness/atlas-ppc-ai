"""Shared UI settings: the sidebar order every signed-in user sees.

Reads are open to any signed-in role. Only an admin can save or reset the
shared order; other users keep their own per-browser order in the frontend.
"""

from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_write_access
from ..schemas import SidebarOrderIn
from ..services import ui_config
from .staff import require_admin

router = APIRouter(prefix="/ui", tags=["ui"])


@router.get("/sidebar-order")
def read_sidebar_order(_actor: str = Depends(require_write_access)) -> dict:
    return ui_config.read_sidebar_order()


@router.put("/sidebar-order")
def save_sidebar_order(
    payload: SidebarOrderIn,
    actor: str = Depends(require_admin),
) -> dict:
    try:
        return ui_config.save_sidebar_order(payload.groups, payload.links, actor)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.delete("/sidebar-order")
def reset_sidebar_order(actor: str = Depends(require_admin)) -> dict:
    try:
        return ui_config.reset_sidebar_order(actor)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
