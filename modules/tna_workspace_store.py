import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd


def _database_path():
    configured_path = os.getenv("ATLAS_TNA_DB_PATH")
    if configured_path:
        return Path(configured_path).expanduser()

    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        base_path = Path(local_app_data)
    else:
        base_path = Path.home() / ".local" / "share"
    return base_path / "AtlasPPCAI" / "tna_workspace.sqlite3"


@contextmanager
def _connect():
    database_path = _database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 20000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _repo_root():
    configured_path = os.getenv("ATLAS_TNA_REPO_PATH")
    if configured_path:
        return Path(configured_path).expanduser()
    base_path = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share")
    if base_path.name == "share" and not base_path.exists():
        base_path = Path.home() / "AtlasPPCAI"
    return base_path / "AtlasPPCAI" / "tna_process_repo"


def _process_folder_name(process_name):
    text = str(process_name or "general").strip()
    folder = re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")
    return folder or "general"


def _process_repo_path(process_name):
    repo_root = _repo_root()
    folder = repo_root / _process_folder_name(process_name)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "process_data.xlsx"


def _safe_date_value(value):
    if value is None or str(value).strip() == "":
        return ""
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    try:
        return pd.to_datetime(value, errors="coerce").strftime("%Y-%m-%d")
    except Exception:
        return str(value).strip()


def _read_process_records(process_name):
    path = _process_repo_path(process_name)
    if not path.exists():
        return pd.DataFrame()
    try:
        table = pd.read_excel(path)
    except Exception:
        try:
            table = pd.read_csv(path)
        except Exception:
            return pd.DataFrame()
    if table.empty:
        return table
    return table.fillna("")


def _write_process_records(process_name, frame):
    path = _process_repo_path(process_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if frame.empty:
        frame = pd.DataFrame(columns=[
            "Order",
            "Design",
            "Process",
            "Revised Commitment",
            "Feedback",
            "Rev.date",
            "RC",
            "Updated by process",
            "Updated at",
        ])
    frame = frame.copy()
    for column in [
        "Order",
        "Design",
        "Process",
        "Revised Commitment",
        "Feedback",
        "Rev.date",
        "RC",
        "Updated by process",
        "Updated at",
    ]:
        if column not in frame.columns:
            frame[column] = ""
    frame = frame[[
        "Order",
        "Design",
        "Process",
        "Revised Commitment",
        "Feedback",
        "Rev.date",
        "RC",
        "Updated by process",
        "Updated at",
    ]]
    try:
        frame.to_excel(path, index=False)
    except Exception:
        csv_path = path.with_suffix(".csv")
        frame.to_csv(csv_path, index=False)


def _upsert_process_revision(process_name, order_no, design_no, commitment_value, feedback, actor_process):
    frame = _read_process_records(process_name)
    if frame.empty:
        frame = pd.DataFrame(columns=[
            "Order",
            "Design",
            "Process",
            "Revised Commitment",
            "Feedback",
            "Rev.date",
            "RC",
            "Updated by process",
            "Updated at",
        ])
    order_text = str(order_no or "").strip()
    design_text = str(design_no or "").strip()
    revision_text = _safe_date_value(commitment_value)
    rev_date = datetime.now().astimezone().strftime("%Y-%m-%d")
    feedback_text = str(feedback or "").strip()
    if order_text and design_text:
        match_mask = (
            frame["Order"].fillna("").astype(str).str.strip().eq(order_text)
            & frame["Design"].fillna("").astype(str).str.strip().eq(design_text)
        )
        if process_name:
            match_mask = match_mask & (
                frame["Process"].fillna("").astype(str).str.strip().eq(str(process_name).strip())
            )
        if match_mask.any():
            frame.loc[match_mask, "Revised Commitment"] = revision_text
            frame.loc[match_mask, "Feedback"] = feedback_text
            frame.loc[match_mask, "Rev.date"] = rev_date
            frame.loc[match_mask, "RC"] = "RC"
            frame.loc[match_mask, "Updated by process"] = str(actor_process or "")
            frame.loc[match_mask, "Updated at"] = _timestamp()
        else:
            frame = pd.concat([
                frame,
                pd.DataFrame([{
                    "Order": order_text,
                    "Design": design_text,
                    "Process": str(process_name).strip(),
                    "Revised Commitment": revision_text,
                    "Feedback": feedback_text,
                    "Rev.date": rev_date,
                    "RC": "RC",
                    "Updated by process": str(actor_process or ""),
                    "Updated at": _timestamp(),
                }])
            ], ignore_index=True)
    _write_process_records(process_name, frame)


def _identity_text(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def initialize_tna_store():
    with _connect() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS tna_commitments (
                entity_key TEXT PRIMARY KEY,
                revised_commitment TEXT NOT NULL,
                feedback TEXT NOT NULL DEFAULT '',
                rev_date TEXT NOT NULL DEFAULT '',
                updated_by_process TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tna_tasks (
                task_id TEXT PRIMARY KEY,
                entity_key TEXT NOT NULL,
                order_no TEXT NOT NULL,
                order_key TEXT NOT NULL,
                design_no TEXT NOT NULL,
                design_key TEXT NOT NULL,
                buyer TEXT NOT NULL DEFAULT '',
                source_process TEXT NOT NULL,
                assigned_process TEXT NOT NULL,
                created_by_process TEXT NOT NULL,
                task_type TEXT NOT NULL,
                title TEXT NOT NULL,
                details TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'Normal',
                due_at TEXT,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Completed')),
                created_at TEXT NOT NULL,
                completed_at TEXT,
                completed_by_process TEXT,
                completion_notes TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_tna_tasks_assignee_status
                ON tna_tasks (assigned_process, status, created_at);
            CREATE INDEX IF NOT EXISTS idx_tna_tasks_order_design
                ON tna_tasks (order_key, design_key);

            CREATE TABLE IF NOT EXISTS tna_history (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_key TEXT NOT NULL,
                order_no TEXT NOT NULL,
                order_key TEXT NOT NULL,
                design_no TEXT NOT NULL,
                design_key TEXT NOT NULL,
                process TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor_process TEXT NOT NULL,
                target_process TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                old_value TEXT NOT NULL DEFAULT '',
                new_value TEXT NOT NULL DEFAULT '',
                task_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tna_history_order_design
                ON tna_history (order_key, design_key, created_at);
            CREATE INDEX IF NOT EXISTS idx_tna_history_entity
                ON tna_history (entity_key, created_at);
            """
        )
        table_info = connection.execute(
            "PRAGMA table_info(tna_commitments)"
        ).fetchall()
        has_rev_date = any(column[1] == "rev_date" for column in table_info)
        if not has_rev_date:
            connection.execute(
                "ALTER TABLE tna_commitments ADD COLUMN rev_date TEXT NOT NULL DEFAULT ''"
            )


def load_tna_commitments():
    initialize_tna_store()
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT entity_key, revised_commitment, feedback, rev_date,
                   updated_by_process, updated_at
            FROM tna_commitments
            """
        ).fetchall()
    return {row["entity_key"]: dict(row) for row in rows}


def save_tna_recommitment(
    entity_key,
    order_no,
    design_no,
    process,
    actor_process,
    revised_commitment,
    feedback,
):
    initialize_tna_store()
    revised_value = revised_commitment.isoformat() if hasattr(revised_commitment, "isoformat") else str(revised_commitment)
    rev_date = _safe_date_value(revised_commitment)
    order_key = _identity_text(order_no)
    design_key = _identity_text(design_no)
    updated_at = _timestamp()
    _upsert_process_revision(
        process_name=process,
        order_no=order_no,
        design_no=design_no,
        commitment_value=revised_commitment,
        feedback=feedback,
        actor_process=actor_process,
    )
    with _connect() as connection:
        current = connection.execute(
            """
            SELECT revised_commitment, feedback, rev_date
            FROM tna_commitments
            WHERE entity_key = ?
            """,
            (entity_key,),
        ).fetchone()
        old_value = current["revised_commitment"] if current else ""
        old_feedback = current["feedback"] if current else ""
        old_rev_date = current["rev_date"] if current else ""
        connection.execute(
            """
            INSERT INTO tna_commitments (
                entity_key, revised_commitment, feedback, rev_date,
                updated_by_process, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(entity_key) DO UPDATE SET
                revised_commitment = excluded.revised_commitment,
                feedback = excluded.feedback,
                rev_date = excluded.rev_date,
                updated_by_process = excluded.updated_by_process,
                updated_at = excluded.updated_at
            """,
            (
                entity_key,
                revised_value,
                feedback.strip(),
                rev_date,
                actor_process,
                updated_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO tna_history (
                entity_key, order_no, order_key, design_no, design_key,
                process, event_type, actor_process, details,
                old_value, new_value, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity_key,
                str(order_no),
                order_key,
                str(design_no),
                design_key,
                process,
                "Commitment revised",
                actor_process,
                feedback.strip() or old_feedback,
                old_value,
                revised_value,
                updated_at,
            ),
        )
        if old_rev_date != rev_date:
            connection.execute(
                """
                UPDATE tna_commitments
                SET rev_date = ?
                WHERE entity_key = ?
                """,
                (rev_date, entity_key),
            )


def create_tna_task(
    entity_key,
    order_no,
    design_no,
    buyer,
    source_process,
    assigned_process,
    created_by_process,
    task_type,
    title,
    details,
    priority,
    due_at,
):
    task_id = str(uuid.uuid4())
    created_at = _timestamp()
    order_key = _identity_text(order_no)
    design_key = _identity_text(design_no)
    due_value = due_at.isoformat(timespec="minutes") if due_at else None
    process_file = _read_process_records(assigned_process)
    task_record = {
        "Order": str(order_no),
        "Design": str(design_no),
        "Process": str(source_process),
        "Assigned Process": str(assigned_process),
        "Task Type": str(task_type),
        "Title": str(title).strip(),
        "Details": str(details).strip(),
        "Priority": str(priority),
        "Created At": created_at,
        "Due At": due_value or "",
        "Status": "Pending",
        "Raised By Process": str(created_by_process),
        "Buyer": str(buyer or ""),
        "Task ID": task_id,
    }
    if process_file.empty:
        process_file = pd.DataFrame([task_record])
    else:
        process_file = pd.concat(
            [process_file, pd.DataFrame([task_record])],
            ignore_index=True,
        )
    _write_process_records(assigned_process, process_file)
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO tna_tasks (
                task_id, entity_key, order_no, order_key, design_no,
                design_key, buyer, source_process, assigned_process,
                created_by_process, task_type, title, details, priority,
                due_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                entity_key,
                str(order_no),
                order_key,
                str(design_no),
                design_key,
                str(buyer or ""),
                source_process,
                assigned_process,
                created_by_process,
                task_type,
                title.strip(),
                details.strip(),
                priority,
                due_value,
                created_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO tna_history (
                entity_key, order_no, order_key, design_no, design_key,
                process, event_type, actor_process, target_process,
                details, task_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity_key,
                str(order_no),
                order_key,
                str(design_no),
                design_key,
                source_process,
                task_type,
                created_by_process,
                assigned_process,
                f"{title.strip()}: {details.strip()}",
                task_id,
                created_at,
            ),
        )
    return task_id


def list_tna_tasks(assigned_process=None, status=None):
    clauses = []
    parameters = []
    if assigned_process:
        clauses.append("assigned_process = ?")
        parameters.append(assigned_process)
    if status:
        clauses.append("status = ?")
        parameters.append(status)
    where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect() as connection:
        rows = connection.execute(
            f"""
            SELECT task_id, entity_key, order_no, design_no, buyer,
                   source_process, assigned_process, created_by_process,
                   task_type, title, details, priority, due_at, status,
                   created_at, completed_at, completed_by_process,
                   completion_notes
            FROM tna_tasks
            {where_clause}
            ORDER BY
                CASE status WHEN 'Pending' THEN 0 ELSE 1 END,
                COALESCE(due_at, '9999-12-31'), created_at DESC
            """,
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def complete_tna_task(task_id, completed_by_process, completion_notes):
    completed_at = _timestamp()
    with _connect() as connection:
        task = connection.execute(
            """
            SELECT entity_key, order_no, order_key, design_no, design_key,
                   source_process, assigned_process, created_by_process,
                   status, title
            FROM tna_tasks
            WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()
        if task is None:
            raise ValueError("The selected TNA task no longer exists.")
        if task["status"] != "Pending":
            raise ValueError("Only pending TNA tasks can be completed.")
        connection.execute(
            """
            UPDATE tna_tasks
            SET status = 'Completed',
                completed_at = ?,
                completed_by_process = ?,
                completion_notes = ?
            WHERE task_id = ? AND status = 'Pending'
            """,
            (
                completed_at,
                completed_by_process,
                completion_notes.strip(),
                task_id,
            ),
        )
        connection.execute(
            """
            INSERT INTO tna_history (
                entity_key, order_no, order_key, design_no, design_key,
                process, event_type, actor_process, target_process,
                details, old_value, new_value, task_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task["entity_key"],
                task["order_no"],
                task["order_key"],
                task["design_no"],
                task["design_key"],
                task["source_process"],
                "Task completed",
                completed_by_process,
                task["created_by_process"],
                completion_notes.strip() or task["title"],
                "Pending",
                "Completed",
                task_id,
                completed_at,
            ),
        )


def import_process_revision_excel(process_name, uploaded_file):
    if uploaded_file is None:
        return 0
    try:
        frame = pd.read_excel(uploaded_file)
    except Exception:
        try:
            frame = pd.read_csv(uploaded_file)
        except Exception:
            return 0
    if frame.empty:
        return 0
    normalized = frame.copy()
    order_columns = ["Order", "Order No", "ORDER NO", "Order Number"]
    design_columns = ["Design", "Design No", "DESIGN NO", "Design Number"]
    process_columns = ["Process", "Process Name", "PROCESS"]
    revised_columns = [
        "Revised Commitment",
        "Revised commitment",
        "Revised Commitment Date",
        "Commitment",
        "RC",
        "Revised Date",
    ]
    feedback_columns = ["Feedback", "Reason / feedback", "Reason", "Comments"]
    revdate_columns = ["Rev.date", "Rev Date", "Revision Date", "Revision Date (day)"]

    for column in ["Order", "Design", "Process", "Revised Commitment", "Feedback", "Rev.date", "RC"]:
        if column not in normalized.columns:
            normalized[column] = ""

    order_column = next((column for column in order_columns if column in normalized.columns), "Order")
    design_column = next((column for column in design_columns if column in normalized.columns), "Design")
    process_column = next((column for column in process_columns if column in normalized.columns), "Process")
    revised_column = next((column for column in revised_columns if column in normalized.columns), "Revised Commitment")
    feedback_column = next((column for column in feedback_columns if column in normalized.columns), "Feedback")
    revdate_column = next((column for column in revdate_columns if column in normalized.columns), "Rev.date")

    saved = 0
    for _, row in normalized.iterrows():
        order_no = str(row.get(order_column, "") or "").strip()
        design_no = str(row.get(design_column, "") or "").strip()
        process_value = str(row.get(process_column, process_name) or process_name).strip() or process_name
        revised_value = row.get(revised_column, row.get("Revised Commitment Date", ""))
        feedback_value = row.get(feedback_column, "")
        if not order_no and not design_no:
            continue
        if not revised_value and not row.get(revdate_column, ""):
            continue
        parsed_rev = pd.to_datetime(revised_value or row.get(revdate_column, ""), errors="coerce")
        if pd.isna(parsed_rev):
            parsed_rev = pd.Timestamp.today().normalize()
        _upsert_process_revision(
            process_name=process_value,
            order_no=order_no,
            design_no=design_no,
            commitment_value=parsed_rev,
            feedback=feedback_value,
            actor_process=process_name,
        )
        saved += 1
    return saved


def get_order_tna_history(order_no, design_no=None):
    clauses = ["order_key = ?"]
    parameters = [_identity_text(order_no)]
    if design_no is not None:
        clauses.append("design_key = ?")
        parameters.append(_identity_text(design_no))
    where_clause = " AND ".join(clauses)
    with _connect() as connection:
        rows = connection.execute(
            f"""
            SELECT event_type, actor_process, target_process, details,
                   old_value, new_value, task_id, created_at, process,
                   order_no, design_no
            FROM tna_history
            WHERE {where_clause}
            ORDER BY created_at DESC, event_id DESC
            """,
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]
