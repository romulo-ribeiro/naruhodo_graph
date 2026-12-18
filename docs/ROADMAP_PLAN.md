# Naruhodo Research Platform — Architecture & Implementation Plan (v2 — Architect-Reviewed)

**Repository:** `/home/romulo/projects/naruhodo_graph` (baseline fork of `PatrickNatan/naruhodo_graph` at `29c6b78`)
**Corpus:** 487 episodes (`#1`–`#481` regular + `extra-01`–`extra-06`, ~332 h, Aug 2016 – Dec 2026; excludes 82 interviews and 37 replays/reposts)
**Core Stack:** WhisperX (`large-v3` FP16 + PT `wav2vec2` word alignment + `pyannote` diarization) · SQLite (`FTS5` + `sqlite-vec`) · `intfloat/multilingual-e5-large` · FastAPI · Vite (Unified SPA Research Studio + persistent sticky `<audio>` player + standalone `grafo.html`)

---

## Architectural Guardrails (Incorporated from Senior Review)

1. **Strict Recording vs. Graph Node Separation:** `recordings` (487 rows, keyed by `guid` / `file_id`) are never conflated with `graph_nodes` (436 rows: 434 from `nodes.csv` + `#480`/`#481`; multipart Part-2s like `#160` map explicitly to Part-1 node `#159` via `graph_node_id`). Graph endpoints project onto `graph_nodes` while resolving every click to the exact `recording` + `[start_sec, end_sec]`.
2. **Unified SPA Shell with Persistent Audio Player:** `index.html` hosts a lightweight client-side tabbed SPA (*Busca · Grafo Auditado · Atlas · Ciência & Evolução · Trilhas*) sharing **one persistent sticky `<audio>` dock** that survives view switches. Patrick Natan’s original `grafo.html` remains intact as a standalone fallback.
3. **Corpus-Level Near-Duplicate Boilerplate Suppression:** Beyond regex rules, passages with high cosine similarity (`> 0.90`) across `>= 8` distinct episodes (recurring sponsor/Telegram/outro reads) are automatically flagged `is_boilerplate=1` before computing UMAP or uncited semantic bridges.
4. **Text + Turn-Structure Speaker Identification (No Audio Re-Download):** Maps `SPEAKER_00/01` → `Ken Fujioka` / `Altay de Souza` / `Outro` directly from WhisperX transcripts (~3 s on CPU), flagging low-confidence episodes explicitly for review.
5. **Required Contextual Retrieval for Search Quality:** Search-only conceptual headers/keywords generated via a short Colab GPU burst (`data/enriched/{file_id}.json`) are required in Phase 1 (verbatim `display_text` stays untouched), gated by passing the `#363` + `#160` top-3 acceptance test across all 487 episodes.
6. **Direct Simplecast Media URLs:** Tracking prefixes (`chtbl.com/track/.../`) are stripped to direct `cdn.simplecast.com` URLs for reliable browser playback & HTTP `Range` seeking (original RSS URL preserved as `raw_enclosure_url`).
7. **3-Tier OpenAlex Bibliometrics Waterfall:** DOI → PMID → high-confidence title search (`>= 0.90` similarity) with explicit match provenance (`exact_doi`, `exact_pmid`, `title_match`, `unmatched`).
8. **v1 Scope Discipline:** Defer LLM *Science Updates / Revision Tracker* to v2; keep Atlas v1 at 487 episode nodes (click to inspect/play passages); keep *Trilhas de Estudo* v1 deterministic (hybrid search + chronological/foundational sequencing + deduplicated reading list).

---

## Parallel Execution Tracks

See [docs/CONTRACTS.md](CONTRACTS.md) for the frozen SQLite schema, JSON artifact schemas, API endpoints, and strict file ownership boundaries.

- **Track A — Identity, Boilerplate & Citation Audit:** `indexer/identify_speakers.py`, `indexer/boilerplate.py`, full-487 `indexer/audit_citations.py`, `indexer/cocitations.py`, `tests/test_citations.py`.
- **Track B — OpenAlex / Crossref Bibliometrics:** `indexer/enrich_bibliometrics.py` (all 487 RSS show notes), `data/works_metadata.json`, `data/science_stats.json`, `tests/test_bibliometrics.py`.
- **Track C — Concept Lifelines & Ken/Altay Dynamics:** `indexer/concept_lifelines.py`, `indexer/speaker_dynamics.py`, `tests/test_analytics.py`.
- **Track D — Colab GPU Enrichment, Full Embeddings, UMAP Atlas & Uncited Bridges *(runs immediately after 487/487 transcription completes)*:** `pilot/enrich_and_embed_colab.py`, `indexer/topics_atlas.py`, full `indexer/related_episodes.py`, `eval/run_eval.py`.
- **Track E — Unified Research Studio UI & Extended API:** `search/api.py`, unified SPA `index.html` + `src/` modules + `search.css` (preserving `grafo.html`).
