"""Extract citeable text from PDF, DOCX, and UTF-8 TXT uploads."""

import re
from io import BytesIO

import pymupdf
from docx import Document as WordDocument
from docx.text.paragraph import Paragraph
from langchain_core.documents import Document

_HEADING_STYLE = re.compile(r"Heading ([1-9])", re.IGNORECASE)
_MARKDOWN_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")


def _pdf_pages(payload: bytes) -> list[Document]:
    pages = []
    with pymupdf.open(stream=payload, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("The PDF is password-protected.")
        for number, page in enumerate(pdf, start=1):
            blocks = page.get_text("blocks", sort=True)
            text_blocks = [b[4].strip() for b in blocks if b[6] == 0 and b[4].strip()]
            if text_blocks:
                pages.append(
                    Document(
                        page_content="\n\n".join(text_blocks),
                        metadata={"location": f"Page {number}"},
                    )
                )
    return pages


def _with_heading(heading: str, location: str) -> str:
    return f"{heading}, {location}" if heading else location


def _record_heading(headings: dict[int, str], level: int, text: str) -> None:
    for current in tuple(headings):
        if current >= level:
            del headings[current]
    if text:
        headings[level] = text


def _table_text(table) -> str:
    rows = []
    for row in table.rows:
        cells = [cell.text.strip() for cell in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _word_blocks(payload: bytes) -> list[Document]:
    word = WordDocument(BytesIO(payload))
    headings: dict[int, str] = {}
    blocks = []
    paragraphs = 0
    tables = 0
    for block in word.iter_inner_content():
        if isinstance(block, Paragraph):
            paragraphs += 1
            text = block.text.strip()
            style_name = block.style.name if block.style else ""
            heading_style = _HEADING_STYLE.fullmatch(style_name)
            if heading_style:
                _record_heading(headings, int(heading_style.group(1)), text)
            location = f"Paragraph {paragraphs}"
        else:
            tables += 1
            text = _table_text(block)
            location = f"Table {tables}"
        if text:
            heading = " / ".join(headings.values())
            blocks.append(
                Document(
                    page_content=text,
                    metadata={"heading": heading, "location": _with_heading(heading, location)},
                )
            )
    return blocks


def _text_sections(payload: bytes) -> list[Document]:
    text = payload.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("The TXT file contains invalid text.")

    sections = []
    headings: dict[int, str] = {}
    section_start = 1
    section_lines = []
    lines = text.splitlines()

    def emit_section() -> None:
        content = "\n".join(section_lines)
        if content.strip():
            sections.append(
                Document(
                    page_content=content,
                    metadata={"line_start": section_start, "heading": " / ".join(headings.values())},
                )
            )

    for number, line in enumerate(lines, start=1):
        match = _MARKDOWN_HEADING.fullmatch(line)
        if match:
            emit_section()
            _record_heading(headings, len(match.group(1)), match.group(2).rstrip(" #"))
            section_start = number + 1
            section_lines = []
        else:
            section_lines.append(line)
    emit_section()

    if lines and not sections and text.strip():
        return [Document(page_content="\n".join(lines), metadata={"line_start": 1, "heading": ""})]
    return sections


PARSERS = {".pdf": _pdf_pages, ".docx": _word_blocks, ".txt": _text_sections}


def extract_document(extension: str, payload: bytes) -> list[Document]:
    """Return source blocks with enough metadata to cite their locations."""
    try:
        blocks = PARSERS[extension](payload)
    except ValueError as exc:
        if isinstance(exc, UnicodeError):
            raise ValueError("The TXT file must be saved as UTF-8.") from exc
        raise
    except Exception as exc:
        raise ValueError(f"The {extension[1:].upper()} file could not be read.") from exc

    if not blocks:
        if extension == ".pdf":
            raise ValueError("The PDF contains no selectable text.")
        raise ValueError("The document contains no readable text.")
    return blocks
