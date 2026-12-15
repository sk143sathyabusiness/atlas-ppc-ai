"""Request/response models for the API."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Source = Literal["YARN", "YD", "YD_WVG", "GREIGE", "FDFP"]


class TaskCreate(BaseModel):
    entity_key: str = ""
    order_no: str = ""
    design_no: str = ""
    buyer: str = ""
    source_process: str = ""
    assigned_process: str = Field(min_length=1)
    created_by_process: str = ""
    task_type: str = "Follow up"
    title: str = Field(min_length=1, max_length=300)
    details: str = ""
    priority: Literal["Low", "Normal", "High", "Critical"] = "Normal"
    due_at: datetime | None = None


class TaskComplete(BaseModel):
    completed_by_process: str = Field(min_length=1)
    completion_notes: str = ""


class CommitmentIn(BaseModel):
    order_no: str = Field(min_length=1)
    design_no: str = ""
    process: str = ""
    revised_commitment: date
    feedback: str = ""
    updated_by_process: str = Field(min_length=1)


class UploadResult(BaseModel):
    upload_id: str
    file_name: str
    source: str
    rows: int
    skipped: int = 0
    status: str = "completed"


class UploadBeginIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=20)
    replace: bool = True


class UploadBatchIn(BaseModel):
    upload_id: str = Field(min_length=1)
    header: list[Any] = Field(min_length=1)
    rows: list[list[Any]] = Field(min_length=1, max_length=1000)
    offset: int = Field(default=0, ge=0)


class UploadFinishIn(BaseModel):
    upload_id: str = Field(min_length=1)
    rows: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    failed: bool = False
    error: str = ""


class StaffIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    contact_name: str = ""
    department: str = ""
    role: str = "viewer"


class StaffPatchIn(BaseModel):
    role: str | None = None
    contact_name: str | None = None
    department: str | None = None


class SidebarOrderIn(BaseModel):
    groups: list[str] = Field(default_factory=list, max_length=100)
    links: list[str] = Field(default_factory=list, max_length=100)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=12)


class AnswerIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class AnswerOut(BaseModel):
    answer: str
    bullets: list[str] = Field(default_factory=list)
    source_screen: str


class ApiMessage(BaseModel):
    detail: str
    data: Any | None = None


class ContactIn(BaseModel):
    buyer: str = ""
    contact_name: str = ""
    email: str = Field(min_length=3, max_length=200)
    person_type: Literal["internal", "client", "merchandiser"] = "client"
    department: str = ""
    created_by: str = ""


class PortalAccessIn(BaseModel):
    order_no: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)


class MerchandiserSendAccessIn(BaseModel):
    buyer_key: str = Field(min_length=1)


class ShareLinkIn(BaseModel):
    order_key: str = Field(min_length=1)
    order_no: str = ""
    buyer: str = ""


class ShareSendIn(BaseModel):
    emails: list[str] = Field(min_length=1, max_length=10)


class QueryCreate(BaseModel):
    order_no: str = ""
    buyer: str = ""
    raised_by: str = ""
    subject: str = Field(min_length=1, max_length=300)
    details: str = Field(default="", max_length=4000)
    severity: Literal["Low", "Normal", "High", "Critical"] = "Normal"


class QueryTransition(BaseModel):
    query_id: str = Field(min_length=1)
    status: Literal["Acknowledged", "Escalated", "Resolved", "Closed"]
    notes: str = Field(default="", max_length=2000)


class TicketOfficial(BaseModel):
    name: str = ""
    email: str = Field(min_length=3, max_length=200)


class TicketCreate(BaseModel):
    from_department: str = Field(default="PPC", min_length=1, max_length=80)
    to_department: str = Field(min_length=1, max_length=80)
    department_email: str = Field(default="", max_length=320)
    order_no: str = Field(default="", max_length=120)
    buyer: str = Field(default="", max_length=120)
    subject: str = Field(min_length=1, max_length=300)
    details: str = Field(default="", max_length=4000)
    priority: Literal["Low", "Normal", "High", "Urgent"] = "Normal"
    has_deadline: bool = False
    deadline: str | None = None
    tagged_officials: list[TicketOfficial] = Field(default_factory=list, max_length=20)
    assigned_to: str = Field(default="", max_length=200)


class TicketTagIn(BaseModel):
    officials: list[TicketOfficial] = Field(min_length=1, max_length=20)
    note: str = Field(default="", max_length=1000)


class TicketTransition(BaseModel):
    status: Literal["Open", "In Progress", "Escalated", "Resolved", "Closed"]
    notes: str = Field(default="", max_length=2000)
    has_deadline: bool | None = None
    deadline: str | None = None
    assigned_to: str | None = None
