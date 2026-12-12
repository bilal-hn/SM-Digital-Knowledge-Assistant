"""Split extracted text while retaining precise source locations."""

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


def chunk_documents(documents: list[Document], document_id: str, name: str) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1200,
        chunk_overlap=150,
        separators=["\n```", "\ndef ", "\nclass ", "\n\n", "\n", " ", ""],
        add_start_index=True,
    )

    chunks = []
    for document in documents:
        for chunk in splitter.split_documents([document]):
            location = document.metadata.get("location")
            if "line_start" in document.metadata:
                offset = chunk.metadata["start_index"]
                start = document.metadata["line_start"] + document.page_content.count("\n", 0, offset)
                end = start + chunk.page_content.count("\n")
                location = f"Line {start}" if start == end else f"Lines {start}–{end}"
                if document.metadata["heading"]:
                    location = f"{document.metadata['heading']}, {location}"
            chunk.metadata = {
                "document_id": document_id,
                "document_name": name,
                "location": location,
                "heading": document.metadata.get("heading", ""),
                "chunk_id": f"{document_id}::{len(chunks) + 1}",
            }
            chunks.append(chunk)
    return chunks
