"""
Ask LawPilot questions from the command line, through the real pipeline
(classifier -> agent -> knowledge-base search -> model -> grounding checks),
without the web app. Read-only: nothing is saved.

    python scripts/ask.py --role CLIENT "What is the liability of a bailee if goods are lost?"
    python scripts/ask.py --role LAWYER "Punishment for cheating under the BNS?" "Rights on arrest under BNSS?"

Writes storage/e2e/ask.json as well.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--role", default="CLIENT", choices=["CLIENT", "LAWYER", "JUDGE", "ADMIN"])
    p.add_argument("--pause", type=float, default=20.0, help="seconds between questions")
    p.add_argument("questions", nargs="*")
    args = p.parse_args()
    questions = args.questions or [
        "What is the liability of a bailee if the goods are lost, under the Indian Contract Act?",
        "What are the essentials of a valid contract under the Indian Contract Act?",
        "What does Article 21 of the Constitution protect?",
    ]

    from app.api.research_routes import get_search_service
    from app.db.session import SessionLocal
    from app.orchestration.graph import LegalOrchestrator
    from app.rag.types import AccessContext

    access = AccessContext(user_id=uuid.uuid4(), roles=frozenset({args.role.lower()}),
                           is_internal=args.role != "CLIENT")
    out = []
    with SessionLocal() as db:
        def retriever(query, state):
            response = get_search_service().search(db, query, access=access, top_k=8)
            return [{"chunk_id": str(c.chunk_id), "text": c.text, "source_title": c.source.source_title,
                     "citation": c.source.citation, "url": c.source.url, "page_number": c.source.page_number,
                     "section_ref": c.source.section_ref,
                     "document_id": str(c.source.document_id) if c.source.document_id else None}
                    for c in response.results]

        orchestrator = LegalOrchestrator(retriever=retriever, retrieval_top_k=8)
        for n, q in enumerate(questions):
            if n:
                time.sleep(args.pause)  # free-tier tokens-per-minute limits
            t = time.time()
            state = orchestrator.run(message=q, roles=[args.role])
            item = {"question": q, "seconds": round(time.time() - t, 1), "answered_by": state.get("answered_by"),
                    "reliable": state.get("reliable"), "warnings": state.get("warnings"),
                    "answer": state.get("answer"),
                    "sources": [f"[{i}] {s['source_title']} {s.get('section_ref') or ''}"
                                for i, s in enumerate(state.get("sources") or [], 1)]}
            out.append(item)
            print(f"\nQ ({args.role}): {q}\n   by={item['answered_by']} reliable={item['reliable']} "
                  f"{item['seconds']}s warnings={item['warnings']}\n   A: {(item['answer'] or '')[:600]}")
    path = BACKEND / "storage" / "e2e" / "ask.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
