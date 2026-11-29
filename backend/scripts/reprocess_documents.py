"""
Re-run the ingestion pipeline (extract -> chunk -> embed -> index) for legal
documents whose stored chunks still contain running headers that the current
chunker removes (Gazette of India headers, browser print headers), or for all
documents with --all.

    python scripts/reprocess_documents.py            # only the affected documents
    python scripts/reprocess_documents.py --list     # show which, change nothing
    python scripts/reprocess_documents.py --all

Each document's old chunks (PostgreSQL) and vectors (Qdrant) are replaced.
A document is unavailable to search only while it is being re-processed.
Needs Docker (PostgreSQL + Qdrant). Run from backend/ with the venv active.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

NOISY_SQL = """
    SELECT d.id, s.title, count(c.id) AS bad
    FROM knowledge_documents d
    JOIN source_versions v ON v.id = d.source_version_id
    JOIN knowledge_sources s ON s.id = v.source_id
    JOIN document_chunks c ON c.knowledge_document_id = d.id
    WHERE c.section_ref ILIKE '%%GAZETTE%%' OR c.text ILIKE '%%THE GAZETTE OF INDIA%%'
       OR c.text ILIKE '%%session.delhi.gov.in%%' OR c.section_ref ILIKE '%%http%%'
    GROUP BY d.id, s.title
    ORDER BY s.title
"""
ALL_SQL = """
    SELECT d.id, s.title, 0 AS bad
    FROM knowledge_documents d
    JOIN source_versions v ON v.id = d.source_version_id
    JOIN knowledge_sources s ON s.id = v.source_id
    WHERE d.processing_status = 'completed'
    ORDER BY s.title
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--all", action="store_true", help="re-process every completed document")
    parser.add_argument("--list", action="store_true", help="only list the documents")
    args = parser.parse_args()

    from sqlalchemy import select, text

    from app.db.session import SessionLocal
    from app.ingestion.tasks import process_uploaded_document
    from app.models.knowledge_document import KnowledgeDocument
    from app.models.role import Role
    from app.models.user import User
    from app.models.user_role import UserRole

    with SessionLocal() as db:
        rows = db.execute(text(ALL_SQL if args.all else NOISY_SQL)).all()
        admin = db.scalars(select(User).join(UserRole, UserRole.user_id == User.id)
                           .join(Role, Role.id == UserRole.role_id)
                           .where(Role.code == "ADMIN", User.is_active.is_(True))
                           .order_by(User.created_at)).first()
    if not rows:
        print("Nothing to re-process: no stored chunk contains the old running headers.")
        return 0
    print(f"{len(rows)} document(s):")
    for row in rows:
        print(f"  {row.title}" + (f"  ({row.bad} chunks with header text)" if row.bad else ""))
    if args.list:
        return 0
    if admin is None:
        print("No active ADMIN account found (needed to record the jobs).")
        return 1

    failed = 0
    for number, row in enumerate(rows, 1):
        started = time.time()
        print(f"\n[{number}/{len(rows)}] {row.title}")
        process_uploaded_document(row.id, admin.id)
        with SessionLocal() as db:
            document = db.get(KnowledgeDocument, row.id)
            status = document.processing_status if document else "missing"
            chunks = db.execute(text("SELECT count(*) FROM document_chunks WHERE knowledge_document_id = :d"),
                                {"d": row.id}).scalar()
        ok = status == "completed"
        failed += 0 if ok else 1
        print(f"    {'OK' if ok else 'FAILED'} status={status}, {chunks} chunks, {time.time() - started:.0f} s")
    print(f"\nDone: {len(rows) - failed} re-processed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
