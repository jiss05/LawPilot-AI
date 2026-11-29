"""
Show what the knowledge-base search returns for a set of questions.

    python scripts/probe_search.py                      # built-in test questions
    python scripts/probe_search.py "your question" ...  # your own

Runs the same search the assistant uses (vector + keyword, fused), as an
admin-level reader, directly against the database and Qdrant. Read-only.
Writes storage/e2e/search_probe.json and prints the top results.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

QUESTIONS = [
    ("What are the essentials of a valid contract under the Indian Contract Act?", ["contract", "10"]),
    ("My client is booked for cheating over a land deal worth Rs 40 lakh. Under which provisions of the "
     "Bharatiya Nyaya Sanhita can he be charged, and what is the maximum punishment?", ["nyaya", "318"]),
    ("What is the punishment for dishonour of a cheque under the Negotiable Instruments Act?", ["negotiable", "138"]),
    ("Police arrested my client without telling him the grounds. What are his rights under the Bharatiya "
     "Nagarik Suraksha Sanhita, and within how many hours must he be produced before a magistrate?", ["nagarik", "47"]),
    ("What are the grounds for divorce under the Hindu Marriage Act?", ["hindu marriage", "13"]),
    ("What is the limitation period for a suit to recover money lent?", ["limitation", ""]),
    ("Within how many days must a public authority reply to an RTI application?", ["information", "7"]),
]


def main() -> None:
    from app.db.session import SessionLocal
    from app.api.research_routes import get_search_service
    from app.rag.types import AccessContext

    questions = [(q, ["", ""]) for q in sys.argv[1:]] or QUESTIONS
    access = AccessContext(user_id=uuid.uuid4(), roles=frozenset({"admin"}), is_internal=True)
    service = get_search_service()
    out = []
    with SessionLocal() as db:
        for question, (want_title, want_section) in questions:
            t = time.time()
            response = service.search(db, question, access=access, top_k=8)
            rows = []
            for rank, r in enumerate(response.results, 1):
                rows.append({"rank": rank, "source": r.source.source_title, "section": r.source.section_ref,
                             "channels": list(getattr(r, "channels", []) or []),
                             "text": " ".join((r.text or "").split())[:160]})
            hit = next((x["rank"] for x in rows if want_title in (x["source"] or "").lower()
                        and (not want_section or want_section in (x["section"] or "") or
                             f"{want_section}." in x["text"][:12])), None)
            out.append({"question": question, "expect": [want_title, want_section], "found_at_rank": hit,
                        "ms": round((time.time() - t) * 1000), "results": rows})
            print(f"\nQ: {question[:100]}\n   expected {want_title} s.{want_section} -> "
                  f"{'rank ' + str(hit) if hit else 'NOT FOUND'}  ({out[-1]['ms']} ms)")
            for x in rows:
                print(f"   {x['rank']}. {x['source'][:40]:40} | {str(x['section'])[:30]:30} | {x['text'][:70]}")
    path = BACKEND / "storage" / "e2e" / "search_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
