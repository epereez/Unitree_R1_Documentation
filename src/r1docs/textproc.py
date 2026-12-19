"""Turn Unitree's Markdown/HTML mix and source files into clean, searchable chunks."""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from typing import Dict, List

# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------
_STYLE = re.compile(r"<(style|script)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_VIDEO = re.compile(r"<video\b[^>]*\bsrc=[\"']?([^\"'\s>]+)[^>]*>(?:\s*</video>)?", re.IGNORECASE)
_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_ROW_END = re.compile(r"</tr\s*>|<tr\b[^>]*>", re.IGNORECASE)
_CELL = re.compile(r"</t[hd]\s*>", re.IGNORECASE)
_BLOCK = re.compile(r"</?(p|div|center|li|ul|ol|table|thead|tbody|h[1-6])\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_MD_IMG = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_ADMON_OPEN = re.compile(r"^\s*!!!\s*(\w+)\s*(.*)$")
_ADMON_CLOSE = re.compile(r"^\s*!!!\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_EMPH = re.compile(r"(\*\*|__)(.+?)\1")
_SPACES = re.compile(r"[ \t\u00a0]+")
_BLANKS = re.compile(r"\n{3,}")
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def cjk_ratio(text: str) -> float:
    letters = sum(1 for c in text if c.isalpha())
    if not letters:
        return 0.0
    return len(_CJK.findall(text)) / letters


def detect_lang(text: str) -> str:
    return "zh" if cjk_ratio(text) > 0.2 else "en"


def _html_to_text(s: str) -> str:
    s = _VIDEO.sub(lambda m: "\n[video] %s\n" % m.group(1), s)
    s = _IMG_TAG.sub("", s)
    s = _BR.sub("\n", s)
    s = _ROW_END.sub("\n", s)
    s = _CELL.sub(" | ", s)
    s = _BLOCK.sub("\n", s)
    s = _TAG.sub("", s)
    return html.unescape(s)


def clean_markdown(md: str) -> str:
    """Strip presentation noise while keeping headings and code blocks intact."""
    md = md.replace("\r\n", "\n")
    md = _STYLE.sub("", md)
    md = _COMMENT.sub("", md)

    out: List[str] = []
    in_code = False
    for line in md.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code = not in_code
            out.append(stripped)
            continue
        if in_code:
            out.append(line.rstrip())
            continue
        m = _ADMON_OPEN.match(line)
        if m:
            kind, title = m.group(1).capitalize(), m.group(2).strip()
            out.append(f"{kind}: {title}" if title else f"{kind}:")
            continue
        if _ADMON_CLOSE.match(line) or _TABLE_SEP.match(line):
            continue
        line = _MD_IMG.sub("", line)
        line = _MD_LINK.sub(r"\1", line)
        line = _html_to_text(line)
        line = _EMPH.sub(r"\2", line)
        if line.lstrip().startswith("|"):
            line = line.strip().strip("|")
        # collapse empty table cells "|  |  |"
        line = re.sub(r"(\s*\|\s*){2,}", " | ", line)
        line = _SPACES.sub(" ", line).strip()
        out.append(line)
    text = "\n".join(out)
    return _BLANKS.sub("\n\n", text).strip()


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
MAX_CHARS = 2400
MIN_CHARS = 120


@dataclass
class Section:
    path: List[str]
    lines: List[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines).strip()


def split_sections(text: str, title: str) -> List[Section]:
    stack: List[tuple] = []  # (level, heading)
    sections = [Section(path=[])]
    in_code = False
    for line in text.split("\n"):
        if line.startswith("```") or line.startswith("~~~"):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m:
            level, heading = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading))
            sections.append(Section(path=[h for _, h in stack]))
        else:
            sections[-1].lines.append(line)
    # A page heading identical to the page title adds nothing.
    for s in sections:
        if s.path and s.path[0].strip().lower() == title.strip().lower():
            s.path = s.path[1:]
    return sections


def _split_long(text: str, limit: int = MAX_CHARS) -> List[str]:
    if len(text) <= limit:
        return [text]
    parts: List[str] = []
    buf: List[str] = []
    size = 0
    in_code = False
    for para in text.split("\n"):
        if para.startswith("```"):
            in_code = not in_code
        buf.append(para)
        size += len(para) + 1
        at_break = size >= limit and not in_code and not para.strip()
        if at_break or size >= limit * 2:
            parts.append("\n".join(buf).strip())
            buf, size = [], 0
    if buf and "\n".join(buf).strip():
        parts.append("\n".join(buf).strip())
    return parts


def chunk_id(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


def chunk_markdown(text: str, *, doc_id: str, title: str, base: Dict) -> List[Dict]:
    """Split cleaned markdown into heading-based chunks (dicts)."""
    sections = split_sections(text, title)
    # Merge tiny sections (often just a heading and one line) into the next one.
    merged: List[Section] = []
    carry = ""
    for sec in sections:
        own = sec.text
        if not own:
            if sec.path:  # empty heading: keep its name as context for the next section
                carry = (carry + "\n" + sec.path[-1]).strip()
            continue
        body = (carry + "\n\n" + own).strip() if carry else own
        if len(body) < MIN_CHARS and sec is not sections[-1]:
            heading = (sec.path[-1] + "\n") if sec.path else ""
            carry = ((carry + "\n") if carry else "") + heading + own
            continue
        carry = ""
        merged.append(Section(sec.path, [body]))
    if carry:
        if merged:
            merged[-1].lines.append("\n" + carry)
        else:
            merged.append(Section([], [carry]))

    chunks: List[Dict] = []
    for sec in merged:
        for i, piece in enumerate(_split_long(sec.text)):
            chunks.append(dict(
                base,
                id=chunk_id(doc_id, " > ".join(sec.path), str(i), piece[:64]),
                doc_id=doc_id,
                title=title,
                heading=sec.path[-1] if sec.path else title,
                section_path=[title] + sec.path,
                text=piece,
                lang=detect_lang(piece),
            ))
    return chunks


def chunk_code(text: str, *, doc_id: str, title: str, base: Dict,
               window: int = 80, overlap: int = 10) -> List[Dict]:
    lines = text.replace("\r\n", "\n").split("\n")
    chunks: List[Dict] = []
    step = max(1, window - overlap)
    for start in range(0, max(1, len(lines)), step):
        piece = "\n".join(lines[start:start + window]).strip()
        if not piece:
            continue
        end = min(len(lines), start + window)
        chunks.append(dict(
            base,
            id=chunk_id(doc_id, str(start)),
            doc_id=doc_id,
            title=title,
            heading=f"lines {start + 1}-{end}",
            section_path=[title, f"lines {start + 1}-{end}"],
            text=piece,
            lang=detect_lang(piece),
            line_start=start + 1,
        ))
        if start + window >= len(lines):
            break
    return chunks
