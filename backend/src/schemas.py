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


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=12)


class ApiMessage(BaseModel):
    detail: str
    data: Any | None = None
