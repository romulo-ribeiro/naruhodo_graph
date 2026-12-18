# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Portuguese-speaking Naruhodo listeners** who half-remember an idea, term, quote, episode or reference and want to find the actual passage or source.
- **Students, teachers and researchers** using the archive for study, teaching, bibliography research and fact-checking.

## Product Purpose

An independent, educational 10-year retrospective and research studio for the Naruhodo! podcast (B9). It makes ten years of episodes searchable and explorable in plain Portuguese: describe an idea without knowing the technical term or episode title, listen to the exact second of the official audio, and follow the studies and sources cited in the show notes.

Success means listeners and the curious public can actually find and hear the right passage and its sources. It is also a public showcase of data, NLP/ML and frontend craft.

## Positioning

A Portuguese-first, evidence-linked research studio over the full Naruhodo archive. It combines transcript-aligned audio search, audited citations, concept lifelines, study trails, a 10-year retrospective and a separate Naruhodo Entrevista layer with suggested guest↔theme bridges — built on Patrick Natan's original community citation graph. It never re-hosts audio or covers, keeps full transcripts private, and never presents a suggested similarity as a citation.

## Operating Context

- **Corpus snapshot:** 487 theme episodes (`#1`–`#481` regular plus `extra-01`–`extra-06`, about 332 h, Aug 2016 – Dec 2026; 37 replays/reposts excluded) plus the 82-episode `Naruhodo Entrevista` spin-off (131.7 h, Sep 2023 – Dec 2026), kept in a separate layer.
- **Source pipeline:** official RSS feed (Simplecast/B9) for audio, covers, notes and metadata; WhisperX `large-v3` (FP16) + Portuguese `wav2vec2` alignment + `pyannote` diarization for transcripts; SQLite with `FTS5` + `sqlite-vec`; `intfloat/multilingual-e5-large` embeddings; OpenAlex for bibliometrics; Pagefind for the static search fallback.
- **Runtime shapes:** Vite SPA (`npm run dev`, `npm run build` to static `dist/`) with static-first CDN delivery; optional local FastAPI backend (`search/api.py`, `127.0.0.1:8765`, `VITE_API_BASE`) for live hybrid search and trails; private `data/` artifacts and the deploy runbook stay out of Git.
- **Interactions:** retrospective tracks, natural-language search with exact-time playback, citation map (plus the preserved standalone `grafo.html`), science & themes, study trails, methodology/credits, and 9:16 Stories.
- **Who does the work:** the author acts as curator/operator and agent-assisted builder; `docs/HANDOFF.md` carries the durable engineering handoff and `docs/CONTRACTS.md` the artifact/API contracts.

## Capabilities and Constraints

- **Retrospective 10 Anos:** two tracks — theme episodes and Naruhodo Entrevista (guest field map, origins panel, guest↔theme bridges) — plus chaptered long-form scroll and Stories 9:16 overlay.
- **Search:** Portuguese natural-language hybrid retrieval (lexical BM25/FTS5 + semantic vectors + contextual retrieval), speaker filter, passage hits and note references, exact-second clips in a persistent audio player, and deduplicated reading lists.
- **Graph and analytics:** audited citation graph with statuses (`verified_both`, `verified_audio_only`, `verified_notes_only`, `discovered_missing`, `unverified`, `edges_csv_only`), uncited semantic bridges, cocitations, concept lifelines, speaker dynamics, Atlas clusters and bibliometrics. Recordings and graph nodes stay separate (`#159`/`#160` share a node but keep distinct audio/evidence).
- **Trilhas:** deterministic study trails combining passages, chronological/foundational ordering and a reading list.
- **Evidence semantics (hard constraint):** an audio claim needs a timestamped passage; a bibliography claim needs the published show-note entry; semantic similarity, cocitation and guest↔theme links are **suggested relationships, never citations** (bridge payloads carry `relation: "suggested_theme_bridge"`, `is_citation: false`).
- **Two-layer corpus (hard constraint):** the 82 interviews have their own metadata, transcript and bridge layer and do not change the 487 theme-episode voice, citation, concept or search metrics.
- **Language and transcript caveat:** interface and content are pt-BR; transcripts are machine-generated ASR (not reviewed by the show). Interview diarization leaves raw `SPEAKER_xx` labels, so bridge attribution is at the interview/guest level, not per-speaker claims.
- **Rights constraints:** independent educational homage with no official or commercial link to B9, Ken Fujioka or Altay de Souza; no audio file or cover illustration is hosted, copied or redistributed — playback and covers load from the official Simplecast CDN with feed parameters preserved; full transcripts stay private and the UI exposes only short excerpts (capped at 240 characters) with playback links; IP rate limits, per-episode excerpt quotas and scraper blocking guard against reconstruction; creator/right-holder requests for adjustment, credit or removal are honored promptly.
- **Open decisions:** permanent public hosting of a live API (beyond static-first + optional local API/tunnel) is not decided; LLM-driven Science Updates / Revision Tracker are explicitly deferred to a possible v2; a public deployment domain/target is not fixed in this record.

## Brand Commitments

- **Identity:** “Naruhodo! 10 Anos (2016–2026)” — an independent cultural and educational homage to Naruhodo! (Ken Fujioka & Altay de Souza / B9), clearly disclaimed everywhere as unofficial and non-commercial.
- **Credits to preserve:** official Naruhodo feed/notes/audio/covers (cover illustrations by Felipe Cruz); Patrick Natan's original `naruhodo_graph` (ISC) as the baseline citation graph; OpenAlex (CC0) as bibliometric source.
- **Voice:** Brazilian Portuguese plain-language science communication; transparent about machine-generated transcripts, uncertainty and evidence limits; never overstates a suggested link as proof.

## Evidence on Hand

- **Corpus & transcripts:** `data/catalog_full.json` (487 theme recordings), `data/interviews.json` + `data/catalog_interviews.json` (82 interviews), `data/transcripts/whisperx-large-v3/` (487 transcripts, private), `data/transcripts/whisperx-large-v3-entrevistas/` (82 transcripts, private), `data/rss_full_notes.json`.
- **Indexes & analytics:** `data/naruhodo_full.db` (FTS5 + sqlite-vec passages), `data/speaker_map.json`, `data/citations_audited.json`, `data/cocitations.json`, `data/related_episodes_full.json`, `data/concept_lifelines.json`, `data/speaker_dynamics.json`, `data/works_metadata.json`, `data/science_stats.json`, `data/atlas_episodes.json`, `data/topics_over_time.json`, `data/interview_bridges.json`.
- **Baseline assets:** `public/data/nodes.csv` and `public/data/edges.csv` (Patrick Natan's graph, preserving the `transcricao_copiada` column and multipart mapping), `data/episode_covers.json` (official CDN cover URLs), `grafo.html` (standalone original graph fallback).
- **Contracts & harnesses:** `docs/CONTRACTS.md` (frozen schemas/endpoints), `docs/ROADMAP_PLAN.md`, `docs/HANDOFF.md` (handoff + 18 Dec 2026 implementation findings), `eval/` evaluation harness, `tests/` pytest suite.
- **Absences to respect:** there is no official endorsement, no user testimonials/customers/case studies/press, no hosted audio or cover files, and no public full-transcript corpus; future work must not fabricate these or claim a partnership.

## Product Principles

1. **Evidence before association.** Separate audio passages, published note references and suggested relations; never let a suggestion quietly become a citation.
2. **Listen at the source.** Every audio result resolves to the exact second of the official recording, with playback counted on the creators' own feed.
3. **Protect the archive's truth.** Keep recordings distinct from graph nodes, preserve raw notes and attribution, and keep the 82 interviews in their own layer so the 487-episode theme metrics remain comparable.
4. **Respect creators and independence.** No re-hosting, short excerpts only, visible independence disclaimers and prompt response to rights-holder requests.
5. **Public usefulness with demonstrated craft.** Accessible Portuguese-first research utility, transparent methodology, and a visibly high-quality data/ML/frontend showcase.

## Accessibility & Inclusion

- **Target:** WCAG 2.1 AA on the web interface — body and placeholder text contrast ≥4.5:1 (large text ≥3:1), keyboard-reachable controls with visible focus, semantic landmarks/labels/ARIA states, and an existing token set documented as passing all active contrast pairs (AA/AAA).
- **Plain language:** Brazilian Portuguese explanations aimed at non-specialists, with terminology introduced in context; responsive desktop/mobile layout and reduced-motion support for animated views.
- **Transcript inclusion caveat:** ASR transcripts (and short excerpts) support comprehension for deaf/hard-of-hearing visitors and language learners, but are machine output and not an official reviewed transcript.
