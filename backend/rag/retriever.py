"""Context formatting adapted from the ScholarsMate RAG retriever."""

import json


def build_context_block(chunks: list[dict]) -> str:
    return json.dumps([
        {
            "citation": index,
            "document": chunk["document_name"],
            "location": chunk["location"],
            "excerpt": chunk["excerpt"],
        }
        for index, chunk in enumerate(chunks, start=1)
    ], ensure_ascii=False)
