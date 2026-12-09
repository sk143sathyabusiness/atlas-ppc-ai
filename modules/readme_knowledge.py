"""Read Me folder: index the files dropped in it and search them for the chatbot."""
import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd

README_DIR = Path(__file__).resolve().parent.parent / "readme"
CHUNK_CHARS = 1200
MAX_CHARS_PER_FILE = 400_000

TEXT_EXT = {".txt", ".md", ".log", ".json", ".xml", ".html", ".htm", ".yaml", ".yml", ".ini"}
SHEET_EXT = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".webm", ".mp3", ".wav", ".m4a"}
STOP_WORDS = {
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "was", "what",
    "which", "who", "how", "me", "my", "give", "show", "tell", "about", "from", "with", "this",
    "that", "please", "pls", "list", "any", "all", "file", "files", "folder", "readme", "read",
}

_cache = {"signature": None, "documents": []}


def ensure_readme_dir():
    README_DIR.mkdir(parents=True, exist_ok=True)
    return README_DIR


def _list_files():
    ensure_readme_dir()
    return sorted(
        p for p in README_DIR.rglob("*")
        if p.is_file() and not p.name.startswith(("~$", "."))
    )


def _read_text_file(path):
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def _read_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        pages.append(f"[Page {number}] " + (page.extract_text() or ""))
    return "\n".join(pages)


def _read_office_xml(path, member_pattern, text_tag):
    parts = []
    with zipfile.ZipFile(path) as archive:
        members = sorted(
            (n for n in archive.namelist() if re.fullmatch(member_pattern, n)),
            key=lambda n: int(re.findall(r"\d+", n)[-1]) if re.findall(r"\d+", n) else 0,
        )
        for index, name in enumerate(members, start=1):
            root = ElementTree.fromstring(archive.read(name))
            texts = [node.text for node in root.iter() if node.tag.endswith(text_tag) and node.text]
            parts.append(f"[Section {index}] " + " ".join(texts))
    return "\n".join(parts)


def _read_sheet_file(path):
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        sheets = {"data": pd.read_csv(path, sep="\t" if suffix == ".tsv" else None,
                                      engine="python", dtype=str)}
    else:
        sheets = pd.read_excel(path, sheet_name=None, dtype=str)
    lines = []
    for sheet_name, frame in sheets.items():
        frame = frame.dropna(how="all").dropna(axis=1, how="all").fillna("")
        lines.append(f"[Sheet {sheet_name}] {len(frame)} rows; columns: "
                     + ", ".join(str(c) for c in frame.columns))
        for _, row in frame.iterrows():
            cells = [f"{col}: {val}" for col, val in row.items() if str(val).strip()]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _describe_media(path, kind):
    stat = path.stat()
    info = [
        f"{kind} file '{path.name}', {stat.st_size / 1024:,.0f} KB, "
        f"modified {datetime.fromtimestamp(stat.st_mtime):%d-%b-%Y}.",
        f"Located in folder: {path.parent.name}.",
    ]
    if kind == "Image":
        try:
            from PIL import Image

            with Image.open(path) as image:
                info.append(f"Image size {image.width}x{image.height}.")
            try:
                import pytesseract

                with Image.open(path) as image:
                    text = pytesseract.image_to_string(image).strip()
                if text:
                    info.append("Text found in image: " + text)
            except Exception:
                pass
        except Exception:
            pass
    info.append("Content is searchable by its file name and folder name only.")
    return " ".join(info)


def _extract(path):
    suffix = path.suffix.lower()
    try:
        if suffix in TEXT_EXT:
            return _read_text_file(path), "Text"
        if suffix in SHEET_EXT:
            return _read_sheet_file(path), "Spreadsheet"
        if suffix == ".pdf":
            return _read_pdf(path), "PDF"
        if suffix == ".docx":
            return _read_office_xml(path, r"word/document\.xml", "}t"), "Word"
        if suffix == ".pptx":
            return _read_office_xml(path, r"ppt/slides/slide\d+\.xml", "}t"), "PowerPoint"
        if suffix in IMAGE_EXT:
            return _describe_media(path, "Image"), "Image"
        if suffix in VIDEO_EXT:
            return _describe_media(path, "Video/Audio"), "Video/Audio"
    except Exception as error:
        return f"Could not read this file: {error}", "Unreadable"
    return f"Unsupported file type {suffix}. File name: {path.name}", "Other"


def _summarise(text, limit=300):
    clean = re.sub(r"\s+", " ", text).strip()
    return clean[:limit] + ("..." if len(clean) > limit else "")


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", str(text).lower()) if t not in STOP_WORDS and len(t) > 1]


def load_documents():
    """Return indexed documents; re-reads only when files were added, changed or removed."""
    files = _list_files()
    signature = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files)
    if signature == _cache["signature"]:
        return _cache["documents"]

    documents = []
    for path in files:
        text, kind = _extract(path)
        text = text[:MAX_CHARS_PER_FILE]
        relative = str(path.relative_to(README_DIR))
        header = f"{relative} {path.parent.name}"
        chunks = [text[i:i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)] or [""]
        documents.append(
            {
                "name": relative,
                "kind": kind,
                "size_kb": round(path.stat().st_size / 1024, 1),
                "modified": datetime.fromtimestamp(path.stat().st_mtime).strftime("%d-%b-%Y"),
                "summary": _summarise(text),
                "chunks": chunks,
                "header_tokens": set(_tokens(header)),
                "chars": len(text),
            }
        )
    _cache["signature"] = signature
    _cache["documents"] = documents
    return documents


def summary_table():
    return pd.DataFrame(
        [
            {
                "File": d["name"],
                "Type": d["kind"],
                "Size (KB)": d["size_kb"],
                "Modified": d["modified"],
                "Summary": d["summary"],
            }
            for d in load_documents()
        ]
    )


def search(question, top_k=5):
    """Return the best matching chunks as dicts with file, score and text."""
    query_tokens = set(_tokens(question))
    if not query_tokens:
        return []
    hits = []
    for document in load_documents():
        name_bonus = 3 * len(query_tokens & document["header_tokens"])
        for number, chunk in enumerate(document["chunks"], start=1):
            chunk_tokens = _tokens(chunk)
            if not chunk_tokens and not name_bonus:
                continue
            counts = pd.Series(chunk_tokens).value_counts() if chunk_tokens else pd.Series(dtype=int)
            score = sum(1 + min(counts.get(t, 0), 3) * 0.3 for t in query_tokens if t in counts.index)
            score += name_bonus
            if score > 0:
                hits.append(
                    {"file": document["name"], "part": number, "score": score,
                     "matched": len(query_tokens & (set(chunk_tokens) | document["header_tokens"])),
                     "text": chunk.strip()}
                )
    hits.sort(key=lambda h: (h["matched"], h["score"]), reverse=True)
    return hits[:top_k]


def is_readme_question(question):
    return bool(
        re.search(r"\b(read\s*me|readme|document|documents|uploaded|knowledge|sop|policy|manual)\b",
                  question, flags=re.IGNORECASE)
    )


def is_listing_question(question):
    return bool(
        re.search(r"\b(what|which|list|show|summary|summari[sz]e)\b.*\b(files?|folder|documents?|read\s*me|readme)\b",
                  question, flags=re.IGNORECASE)
    )


def answer_from_readme(question, ask_llm=None):
    """Return a chat answer dict, or None when the folder has nothing relevant."""
    documents = load_documents()
    if is_listing_question(question) or (is_readme_question(question) and not _tokens(question)):
        if not documents:
            return (f"The Read Me folder is empty. Drop PDF, Word, Excel, CSV, text, image or "
                    f"video files into `{README_DIR}` and ask me again.")
        return {
            "text": f"### Read Me folder - {len(documents)} file(s)\nFolder: `{README_DIR}`",
            "tables": [("Files and summaries", summary_table())],
        }

    hits = search(question)
    if not hits:
        return None
    sources = ", ".join(dict.fromkeys(h["file"] for h in hits))
    evidence = "\n\n".join(f"[{h['file']} part {h['part']}]\n{h['text']}" for h in hits)

    answer = None
    if ask_llm is not None:
        try:
            answer = ask_llm(
                "Answer the question using only the Read Me folder excerpts below. "
                "Quote file names as sources. If the excerpts do not contain the answer, say so.\n\n"
                f"EXCERPTS:\n{evidence}\n\nQUESTION: {question}"
            )
        except Exception:
            answer = None
    if not answer or not str(answer).strip():
        answer = "Here are the most relevant excerpts I found:"
    return {
        "text": f"{answer}\n\n_Sources: {sources}_",
        "tables": [
            (
                "Matching excerpts",
                pd.DataFrame(
                    [{"File": h["file"], "Part": h["part"], "Excerpt": _summarise(h["text"], 400)}
                     for h in hits]
                ),
            )
        ],
    }


def save_uploaded(name, data):
    ensure_readme_dir()
    target = README_DIR / Path(name).name
    target.write_bytes(data)
    return target
