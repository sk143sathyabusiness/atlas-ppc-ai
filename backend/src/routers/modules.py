from fastapi import APIRouter, HTTPException

from ..services import modules

router = APIRouter(prefix="/modules", tags=["modules"])

MODULES = ("sources", "yarn", "yd", "greige", "fdfp", "flow", "master")


@router.get("")
def index() -> list[dict[str, str]]:
    return [
        {"key": "sources", "label": "Sources"},
        {"key": "yarn", "label": "Yarn"},
        {"key": "yd", "label": "YD"},
        {"key": "greige", "label": "Greige"},
        {"key": "fdfp", "label": "FDFP"},
        {"key": "flow", "label": "Production flow"},
    ]


@router.get("/{name}")
def module(name: str) -> dict:
    if name.lower() not in MODULES:
        raise HTTPException(status_code=404, detail=f"Unknown module '{name}'.")
    try:
        return modules.build(name)
    except Exception as error:  # surface a readable message to the console
        raise HTTPException(status_code=502, detail=str(error)) from error
