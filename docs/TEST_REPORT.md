# LawPilot AI – System and Security Test Report (SCRUM-30)

**Date:** 27 November 2026, re-tested 29 November 2026 · **Branch:** `feature/llm-orchestration` (master merged on 26 Nov) · **Tester:** Jiss K Thomas

## Result

**594 automated tests pass, 0 fail, 1 skipped** (the real OCR model test). This includes the 30
database integration tests, now run against a real PostgreSQL. The live end-to-end check against the
running system is reported below (*Live end-to-end check*). Frontend: 0 lint problems, build OK.

| Area | Tests | Result | Where |
| --- | --- | --- | --- |
| System and security (auth, roles, uploads, agent workflows, failures) | 62 | Pass | `tests/system/` |
| Safe responses (reliability, conflicts, secrets, error handling) | 19 | Pass | `tests/safety/` |
| Citation verification | 16 | Pass | `tests/verification/` |
| Agents (lawyer, judge support, neutrality, case brief) | 37 | Pass | `tests/agents/` |
| Orchestrator and assistant API | 41 | Pass | `tests/orchestration/` |
| Model gateway, Ollama provider, evaluation | 35 | Pass | `tests/llm/` |
| Ingestion (extraction, OCR, chunking, indexing) | 124 pass, 1 skipped | Pass | `tests/ingestion/` |
| Auth, RBAC, drafts, retrieval, ranking, filters | 130 | Pass | `tests/test_*.py` |
| Database integration (real PostgreSQL) | 30 | Pass | `tests/integration/` |
| Frontend build and lint | build OK, 0 lint problems | Pass | `frontend/` |

How to repeat: `cd backend && pytest` (unit + system), then with the Docker PC on:
`TEST_DATABASE_URL=postgresql+psycopg://legal_ai_user:local_dev_password@localhost:5432/legal_ai pytest`.
Frontend: `cd frontend && npm run lint && npm run build`.

**Live end-to-end check** (whole running system, every role): with the backend, Docker and Ollama
running, `cd backend && python scripts/e2e_check.py`. It creates temporary test accounts, exercises
health, login, role security, the client / lawyer / judge agents, grounding, citations, case
briefs, matters + drafts + second-lawyer approval + Word export, admin monitoring and
upload → index → search → delete, then removes everything it created. Report:
`backend/storage/e2e/report.md`. Search quality only: `python scripts/probe_search.py`.

**Latest live run (2026-11-29, Groq `openai/gpt-oss-120b` with Ollama fallback):** PASS 95 · FAIL 0 · WARN 0. 25 model calls, all served by Groq, average 1.0 s per call.

## Acceptance criteria

| Criterion | Evidence | Status |
| --- | --- | --- |
| Authentication and role restrictions work correctly | 16 protected endpoints return 401 without a token; forged, unsigned (`alg: none`), expired and malformed tokens are refused; deleted, deactivated and unverified accounts are refused; 9 endpoint groups refuse every wrong role with 403; the frontend `RequireRole` guard sends users to their own workspace | Pass |
| Unauthorized document uploads are rejected | Clients, lawyers and judges get 403; no token gets 401; admins uploading `.exe`, `.docx`, a wrong content type, or HTML renamed to `.pdf` get 400 | Pass |
| All three agent workflows are tested | Client, Lawyer and Judge Support each answer end to end through `POST /api/v1/assistant/chat` with verified citations; 5 role/agent combinations that are not allowed return 403; `/assistant/agents` lists only permitted agents | Pass |
| Retrieval and citation verification work correctly | Hybrid retrieval unit tests; 16 citation-verification tests (missing source, bad reference number, wrong title, old edition, missing locator, invented quote); answers with failed citations are marked unreliable | Pass (live retrieval: run integration tests) |
| Model and database failures are handled safely | Model outage returns a plain "temporarily unavailable" answer marked unreliable; a database outage returns a generic 500 with a request ID and no connection string, password, host or stack trace; chat still answers when saving the conversation fails | Pass |
| Test results and defects are documented | This report | Done |

## Defects found

| ID | Severity | Defect | Status |
| --- | --- | --- | --- |
| D0 | High | Found in manual testing: an answer about bail named "Sections 462 and 463 of the Code of Criminal Procedure, 1974", which are not in any retrieved source (the sources were Contract Act bailment sections), yet it was shown as reliable because the cited source existed | Fixed: every section, article and Act named in an answer must appear in the retrieved sources (`app/verification/provisions.py`); otherwise the answer is marked unreliable and the notice names the unsupported law |
| D1 | High | Draft export only needed the author's own review; no second-person approval | Fixed (SCRUM-24) |
| D2 | High | Form validation errors echoed back submitted values, including passwords | Fixed (SCRUM-27, `app/main.py`) |
| D3 | Medium | Any signed-in user could open `/admin` pages by URL (the API already blocked their data) | Fixed (`RequireRole`, SCRUM-28) |
| D4 | Medium | When the knowledge base was down, answers said "no sources found" instead of "search unavailable" | Fixed (SCRUM-27) |
| D5 | Medium | Frontend ignored `VITE_API_BASE_URL` and always called `localhost:8000` | Fixed (`frontend/src/services/api.js`) |
| D6 | Medium | An expired session left screens half-loaded | Fixed (401 interceptor sends the user to login) |
| D7 | Low | Ollama settings test failed when a developer `.env` was present | Fixed (test isolation) |
| D8 | Medium | No rate limit or lockout on `POST /api/v1/auth/login` (brute-force risk) | Open – recommend for next sprint |
| D9 | Medium | CORS only allows `http://localhost:517x`; a deployed frontend on another host will be blocked | Open – set before deployment |
| D10 | Medium | Model latency on CPU: p95 about 82 s, above the original 60 s target (90 s agreed for CPU) | Open – accepted for MVP; GPU recommended |
| D11 | Medium | Model content accuracy is borderline: 75 % against a 70 % target; `cheque_bounce` and `tenant_eviction` cases fail in the latest run | Open – see `EVALUATION.md` |
| D12 | Low | `app/db/session.py` calls `load_dotenv()`, which copies `.env` into the process environment (cause of D7) | Open |
| D13 | Low | Access token is kept in `localStorage`, readable by any injected script | Accepted risk for MVP |
| D14 | Low | 4 lint errors (setState inside effects) in `AdminLegalSources`, `AdminOverview`, `AdminUsers` (existed before this sprint) | Open |
| D15 | High | Assistant answered from model memory when the uploaded documents did not cover the question (e.g. named IPC s.302 / BNS s.262 with only Contract Act sources) | Fixed: source-only prompt with a `NO_ANSWER_AVAILABLE` signal, plus a hard gate that replaces any answer naming law not in the sources, or citing no source, with "No answer available" (`tests/safety/test_grounding_gate.py`) |
| D16 | High | Lawyers' questions were routed to the plain-language client agent (intent "legal information" preferred the client agent for anyone allowed to use it) | Fixed: lawyers always get the lawyer agent; "explain to my client in simple terms" still hands off to the client agent |
| D17 | High | Chat search was hard-coded to 5 passages; with ~20 Acts the passage that answers the question was often crowded out | Fixed: 8 passages (`CHAT_RETRIEVAL_TOP_K`), shared by chat, drafts and case briefs |
| D18 | High | Search ignored the Act a question names ("under the Bharatiya Nyaya Sanhita") and keyword ranking weighted every word equally, so BNSS "charge" sections beat BNS s.318 for a cheating question | Fixed: Act-aware search (`app/rag/act_scope.py`: titles + abbreviations such as BNS, BNSS, NI Act, RTI, POCSO) fused with the normal search, and BM25-style rare-word weighting in the keyword channel (cached word counts). Probe: HMA s.13 rank 1, BNSS s.58 rank 2, BNS s.318(4) rank 3, RTI s.7 rank 7 |
| D19 | High | Follow-up questions ("explain that in simpler words") were rejected as off-topic and searched without context | Fixed: a follow-up in a legal conversation is classified and searched together with the previous question; off-topic messages (recipes etc.) are still rejected |
| D20 | High | gpt-oss (Groq) cites as 【1】; these were not recognised, so answers looked uncited and drafts with a quote were blocked from approval | Fixed: 【n】 / 【n†…】 normalised to [n] in agent output and in verification |
| D21 | Medium | Two chunks of the same long section were reported as "conflicting editions", marking correct answers unreliable | Fixed: only chunks from different documents (editions) can conflict |
| D22 | Medium | The "conflicting sources" note was pasted into the text of generated legal drafts | Fixed: drafts report conflicts in `warnings` only |
| D23 | Medium | Reasoning model (gpt-oss) spent the whole token budget "thinking": empty classifier replies and truncated answers | Fixed: `LLM_REASONING_EFFORT` and `LLM_REASONING_TOKEN_BUDGET` |
| D24 | Medium | Tests read the developer's real `backend/.env` (provider, key, model) | Fixed: tests ignore `.env` and `LLM_*` variables |
| D25 | High (data) | NI Act and Transfer of Property Act were imported from an outdated court web page (NI s.138: "one year" / "fifteen days"; current law: two years / thirty days after the 2002 amendment) | Open: kept at the owner's request. Importer now rejects outdated copies (`must_contain` in `law_manifest.json`) and prefers the Ministry of Finance copy of the NI Act. Replace both with current official copies before release |
| D26 | Low | "Essentials of a valid contract" does not retrieve Contract Act s.10 (no shared words; small embedding model) | Open: known limit of `bge-small`; a larger embedding model or a reranker would fix it |
| D27 | High | Gazette running headers ("Sec. 1] THE GAZETTE OF INDIA EXTRAORDINARY 87 ___") and browser print headers sat inside chunks and were used as section labels (203 of 437 BNS chunks). BNS s.318(4) was labelled "Sec. 1] THE GAZETTE…", so a correct "Section 318" answer could not be verified and was withheld | Fixed: cleaner removes these lines wherever they appear (chunker 1.2); `scripts/reprocess_documents.py` re-chunked and re-indexed the 8 affected Acts (≈1,000 chunks) |
| D28 | Medium | Defined terms in drafts (hereinafter “the Claimant”) were treated as unattributed quotations, blocking approval | Fixed: defined terms and 1–2 word quoted labels are not checked as quotations; real quotations still are |
| D29 | High | Agents refused ("No answer available") when the sources were on the right topic but did not contain the exact sentence (client agent, bailee question) | Fixed: prompt defines a relevant source as one on the same legal topic and requires an answer from it, stating what is not covered; a cited partial answer that also flags the uncovered part is kept (the grounding gate still checks it) |
| D30 | Medium | Everyday words and statute wording have different stems ("lost" vs "loss", "bounced" vs "dishonour"), so the keyword search missed provisions such as Contract Act s.152 | Fixed: small everyday-to-statute word map added to the keyword query (`expand_query`) |
| D14 | — | 4 old frontend lint errors | Fixed: 0 lint errors (admin pages load data in promise callbacks; `auth.js` keeps error causes) |

## Not yet run

These need the Docker PC and Ollama, and are on the release checklist:

1. Database integration tests (24) with `TEST_DATABASE_URL`.
2. `alembic upgrade head` on the real database (offline check passed, see `MIGRATIONS.md`).
3. `python scripts/smoke_test.py` against the running backend.
4. Manual walk-through of every role in the browser (checklist in `RELEASE.md`).
