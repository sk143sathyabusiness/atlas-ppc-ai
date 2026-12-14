"""Department Support Ticket System endpoints."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from ..auth import require_write_access
from ..schemas import TicketCreate, TicketTagIn, TicketTransition
from ..services import tickets as ticket_service

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.get("/meta")
def meta() -> dict:
    return ticket_service.ticket_meta()


@router.get("")
def list_tickets(
    status: str | None = Query(default=None),
    to_department: str | None = Query(default=None),
    deadline_state: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> dict:
    return ticket_service.list_tickets(
        status=status,
        to_department=to_department,
        deadline_state=deadline_state,
        search=search,
    )


@router.post("")
def create_ticket(
    payload: TicketCreate,
    background_tasks: BackgroundTasks,
    actor: str = Depends(require_write_access),
) -> dict:
    try:
        created = ticket_service.create_ticket(payload, actor)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    # Mail after the response: a slow Gmail call must never lose the ticket.
    background_tasks.add_task(
        ticket_service._send_ticket_mails_background,
        created,
        headline=f"New department support request from {created['from_department']} to {created['to_department']}.",
        actor=actor,
    )
    return created


@router.get("/{ticket_id}/events")
def ticket_events(ticket_id: str) -> list[dict]:
    return ticket_service.list_events(ticket_id)


@router.post("/{ticket_id}/tag")
def tag_officials(
    ticket_id: str,
    payload: TicketTagIn,
    background_tasks: BackgroundTasks,
    actor: str = Depends(require_write_access),
) -> dict:
    try:
        updated = ticket_service.tag_officials(ticket_id, payload, actor)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    background_tasks.add_task(
        ticket_service._send_ticket_mails_background,
        updated,
        headline=f"You have been tagged on support ticket {updated['ticket_code']}.",
        actor=actor,
        extra_note=payload.note.strip(),
        extra_officials=ticket_service._normalize_officials(payload.officials),
    )
    return updated


@router.post("/{ticket_id}/transition")
def transition_ticket(
    ticket_id: str,
    payload: TicketTransition,
    background_tasks: BackgroundTasks,
    actor: str = Depends(require_write_access),
) -> dict:
    try:
        updated = ticket_service.transition_ticket(ticket_id, payload, actor)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if payload.status in ("Escalated", "Resolved") and updated.get("email_results"):
        background_tasks.add_task(
            ticket_service._send_ticket_mails_background,
            updated,
            headline=f"Support ticket {updated['ticket_code']} marked {payload.status}.",
            actor=actor,
            extra_note=payload.notes.strip(),
        )
    return updated
