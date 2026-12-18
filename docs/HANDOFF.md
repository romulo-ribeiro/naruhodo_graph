# Naruhodo passage search — agent handoff

Prepared 14 December 2026. Working directory on the original server: `/home/romulo/projects/PP/naruhodo`.

## Objective and first research question

Build a Portuguese-language research tool for listeners of Naruhodo. Someone who remembers an idea but has forgotten the terminology or episode title should be able to describe it, listen to the relevant passage, and follow the hosts’ sources. Exclude interview episodes before ingestion. Preserve individual recordings of multipart discussions.

The first query is **“metodologias de mudança de hábitos”**. It exercises two different routes to evidence:

| Desired result | Why it belongs | Acceptance test |
|---|---|---|
| #363, *Jejum de dopamina funciona?* | A discussion about spending half an hour on Stories and the cost of switching activities is relevant to changing habits. | In the first three passage results, show the excerpt and play the corresponding recording at the discussion. Establish the exact offset by listening before tuning retrieval. |
| #160, *A ciência consegue explicar tudo? — Parte 2* | The published notes list the Quatro de 15 episode *Mudança de hábitos e emagrecimento*. | In the first three bibliography results, show the actual note entry and link to the referenced work. “Ver no grafo” should focus #159, the node representing both parts. |

A transcript mirror supports the #363 lead. The timestamp still needs validation for the feed edition. The #160 evidence is a published reference and can be indexed before its audio is transcribed. [#363 transcript](https://pickscribe.com/pt/v/908qoFZG8rY) · [#160 notes](https://podcasts.apple.com/br/podcast/naruhodo-160-a-ci%C3%AAncia-consegue-explicar-tudo-parte-2-de-2/id1146613549?i=1000424558441) · [Referenced work](https://quatrode15.com.br/podcast-58-mudanca-de-habitos-para-emagrecer/)

## Repository and artifacts

**Start in a separate checkout of the intended fork.** The current directory resolves to the parent Git repository at `/home/romulo/projects/PP`, whose origin is `romulo-ribeiro/pp-healthcare-ops`. No Naruhodo fork was created in this session. Treat these workspace files as inputs to transfer deliberately. The graph application, search backend, CocoIndex flow, embeddings and published site are pending.

| Relative path | Contents and use |
|---|---|
| [public/data/nodes.csv](../public/data/nodes.csv) | Enriched semicolon-delimited graph nodes. The first field is the user’s manual copy tracker. Preserve edits to it. Each primary video has a URL, and a second URL identifies the other recording in a multipart pair. |
| [pilot/catalog.json](../pilot/catalog.json) | Frozen selection of 20 numbered non-interview recordings including #159, #160 and #363, with GUID, enclosure URL and RSS transcript-track inventory. |
| [pilot/transcribe_gpu.py](../pilot/transcribe_gpu.py) | Linux/WSL Small GPU batch. Downloads and retains MP3s, hashes the bytes, writes timestamped JSON and resumes completed episodes. Starts with #363. Requires adjacent catalog.json. |
| [pilot/benchmark_machine1.py](../pilot/benchmark_machine1.py) | Small CPU/GPU comparison on the same ten-minute excerpt of #363. |
| [pilot/compare_episode1.py](../pilot/compare_episode1.py) · [Windows launcher](../pilot/compare_windows.cmd) | Compares Large V3 with a saved Small transcript for the specific #1 recording. Checks SHA-256, accepts CPU or CUDA, and scores six known misses. |
| [pilot/transcribe.py](../pilot/transcribe.py) | Earlier server CPU runner. Local inspection found the #363 MP3 but no completed numbered transcript JSONs in pilot/. Laptop runs and their outputs are separate. |
| [Implementation plan](superpowers/plans/2026-11-25-naruhodo-passage-search.md) | Proposed files, data flow, test cases and staged implementation checklist. A checklist item is not evidence that the feature exists. |

The most promising existing asset is Patrick Natan’s interactive citation graph. At inspected commit `29c6b78` it had 430 nodes through #474 and 1,401 directed citation rows. Its static Vite interface uses Graphology, Sigma and ForceAtlas2. The collection method and supporting passages for those edges were undocumented. Keep their attribution. The package declares ISC and the inspected tree had no standalone data-license statement. The local CSV extends the catalog through **#479**, with **434 rows and 45 second-part links**. The extension adds recordings; it does not establish new citation edges. The feed also contains unnumbered specials and replays outside this snapshot. [Upstream baseline](https://github.com/PatrickNatan/naruhodo_graph/tree/29c6b78)

## Transcript sources and fidelity

- Use the [publisher’s RSS feed](https://feeds.simplecast.com/hwQVm5gy) for recording identity, audio and original notes. Earlier inspection counted 603 items, 603 audio enclosures and zero transcript elements; this is a dated snapshot. The 20 recordings total about 12 h 8 min. The earlier 346 h 47 min archive estimate covers 522 entries after removing interview-labeled titles and still includes specials and replays.
- Prefer Portuguese transcripts reviewed against the released edit by the Naruhodo team. No complete public collection was verified. The published contact is podcast@naruhodo.com.br. No outreach was sent.
- For manual YouTube copies, preserve the watch URL, timestamps and caption label, including auto-generated status. The official caption download endpoint requires editor permission. A failed automated caption check leaves availability unknown. Use timed local ASR where usable captions are missing. [YouTube API](https://developers.google.com/youtube/v3/docs/captions/download)
- Bind every timestamp to its own media asset. YouTube offsets play the exact upload. Feed offsets play the retained bytes identified by SHA-256. Ads and intros can differ even under the same title. Keep raw text and reviewed corrections separately with passage-level review status. The CSV checkbox tracks manual copying, not accuracy; a multipart row is complete when both parts are copied.

## Hardware evidence and transcription decision

The user’s Core 7 150U laptop has 32 GB RAM and a GeForce MX570 A with 2,048 MiB VRAM. All figures below are user-reported inference timings. The server exposes four EPYC vCPUs and no compute GPU. The older Inspiron 5437 was considered for storage.

| Model and recording | Runtime | Interpretation |
|---|---:|---|
| Small, 10 min of #363, WSL CPU / GPU | 139.3 s / 48.0 s | GPU is a fast first pass, approximately 58 min for the pilot if speed holds. |
| Large V3, full #1 (458 s), WSL CPU / GPU | 575.3 s / 551.1 s | GPU succeeded despite limited VRAM. Pilot GPU projection is about 14 h 36 min from one short episode. |
| Large V3, same #1, native Windows GPU | 607.6 s | Same targeted score as WSL. Continue with the working WSL setup. Memory spill was suggested but never measured. |

Small missed both occurrences of *bebedor de chá*, the distinction *eficiência e eficácia*, *público leigo*, *no controle de diabetes*, and the term *neuroparalisante*. Large V3 recovered five of the six occurrences, counting a spelling variant; both models still heard *público legal*. These examples were selected from known Small errors. Score unbiased excerpts and inspect new errors before drawing corpus-wide accuracy conclusions.

**Important batch detail:** the current GPU batch still selects Small and writes Small provenance. Before a Large V3 batch, make model selection explicit, persist the actual model, and isolate outputs or include model/settings in resume validation. Reuse retained MP3s to keep the edition fixed. Inspect the laptop’s existing output inventory first. The full pilot has not been verified here.

## Proposed architecture and user experience

1. **Catalog recordings.** Import the feed using recording GUID as the durable identifier. Map numbered recordings to optional graph nodes; #159 and #160 share a graph node and keep distinct audio, evidence and bibliography. Retain the source URL and original show notes. Classify interviews before expensive work.
2. **Incremental indexing with CocoIndex.** Split audio/transcript processing from note parsing. Key transcription work by recording bytes, model and settings; version reviewed text and embedding configurations separately. Editing a reference should only rebuild affected rows. CocoIndex’s podcast example demonstrates incremental ingestion and extraction. Adapt it to RSS rather than adopting its full entity graph. [Example](https://cocoindex.io/docs/examples/podcast-to-knowledge-graph/)
3. **Store evidence in Postgres with pgvector.** Suggested records are episode, media asset, transcript segment, searchable passage, bibliographic work and episode-to-work reference. Each searchable item carries its evidence type, source and exact displayed text. Group segments into roughly 60–120-second passages, preserve sentence offsets, and suppress repeated ads/intros in retrieval. Keep raw notes for every citation. Resolve DOI or canonical target URLs first; retain uncertain matches for review.
4. **Hybrid Portuguese retrieval.** Combine Portuguese lexical search and a multilingual passage encoder. Retrieve passages and bibliography separately, fuse ranked candidates, and collapse overlapping hits. Return episode number, evidence kind, excerpt, source URL, playback bounds or reference target, and optional graph node ID. A listing in the notes alone supports “referência nas notas.” An audio claim needs a passage.
5. **Extend the existing frontend.** Put search at the landing page. Show “Trecho do episódio” with playback and “Referência nas notas” with its original source. Support reverse lookup from a work to episodes listing it. “Ver no grafo” opens the existing citation neighborhood. Semantic similarity is a suggested relationship and must never silently become a citation edge. Keep direct access to the graph and its existing navigation.
6. **Verify by listening.** Borrow Plaice to Know’s practice of reopening source context before displaying extracted evidence. Judge whether the passage explains the idea, preserves the speaker’s attribution and starts at a usable moment. Keep the pilot local initially; the upstream static host alone cannot serve the proposed Python API. [Methodology](https://www.plaicetoknow.com/methodology)

## Next session sequence

- Establish the separate fork checkout and transfer the enriched CSV without losing manual tracking values. Verify that every original citation edge still resolves.
- Inventory and import existing laptop transcripts, including source files and model metadata. Obtain an audio-verified time window for #363 and the raw publisher note for #160. Save these independently of the retrieval code.
- Build a vertical slice using those two real recordings: notes parser, timed passage import, local search API, results with playback, and graph focus. Exercise it through the browser with the habits query.
- Extend to all 20 recordings. Compare lexical-only and hybrid top-three results on held-out Portuguese queries, including paraphrases, names, bibliographic searches and unrelated queries. Track coverage, source correctness, listening accuracy, elapsed indexing time and failed inputs.
- Decide on full-archive indexing, model choice and hosting using the measured pilot results. Keep model-generated associations inspectable and avoid retraining or tuning on the held-out answers.

## Implementation update — 18 December 2026

The platform is now implemented in `/home/romulo/projects/naruhodo_graph` (branch `main`). This section records what shipped beyond the original handoff and the findings that matter for the next session.

### Delivered

- **Naruhodo Entrevista layer (separate from the 487 theme episodes).** Metadata catalog for the 82 interview episodes (11 Sep 2023 → 7 Dec 2026, 131.7 h, 96.4 min average; fields: saúde 31, humanas 16, vida 15, exatas 12, comunicação 8; 66/82 with an institution mapped, 7 without bios). Built by `indexer/build_interviews_catalog.py` (`--feed-xml` for offline snapshots, `--transcripts-only` to refresh `has_transcript`/summary without re-fetching the feed) into `data/interviews.json` + `data/catalog_interviews.json`.
- **82/82 interview transcripts.** `data/transcripts/whisperx-large-v3-entrevistas/entrevista-01…82.json` produced on Colab (WhisperX `large-v3` FP16 + wav2vec2 pt alignment + `pyannote/speaker-diarization-3.1`). They remain a separate layer: they do not change voice, citation, concept or search metrics for the 487 theme episodes.
- **“Convidado ↔ tema” bridges (handoff option 7).** `indexer/interview_bridges.py` builds `data/interview_bridges.json` with two deterministic signals:
  1. the 16 curated concept patterns from `indexer/concept_lifelines.py` applied to interview transcripts, cross-referenced with theme-episode mentions in `data/concept_lifelines.json`;
  2. a TF-IDF cosine fallback between guest speech and theme-episode passages in `data/naruhodo_full.db` (boilerplate suppressed, unigrams + bigrams, `min_df=2`, `max_df=0.6`, 80k features) for topics outside the curated set.
  Every row carries `relation: "suggested_theme_bridge"` and `is_citation: false`; the payload carries an explicit disclaimer that these are suggested relations, never citations or bibliographic references.
- **Bridge API / static delivery.** `GET /api/interview-bridges` (graceful `available: false`, Chartable media URLs normalised to direct CDN), health layer flag `interview_bridges`, static export `interview_bridges.json`, and build-id-versioned static fallback (`?v=<BUILD_ID>`) for both `interviews.json` and `interview_bridges.json`.
- **Retrospectiva chapter UI.** Series switcher between the theme and interview tracks (`#retro-entrevistas`), animated map of the 82 guests, guest origins panel (all institutions listed, including count 1), “PONTES CONVIDADO ↔ TEMA” panel with concept chips, radial guest ↔ concept ↔ theme-episode SVG map, excerpt playback, compact suggested-theme chips on guest cards, dynamic transcription status pill and updated methodology note.
- **Graph view motion.** The constellation uses `d3-force` (link, charge, collide, weak position anchors) with a drift clamp and `prefers-reduced-motion` guard; the timeline layout is now year-banded into non-overlapping lanes, and overlap padding was tightened.

### Findings and decisions

- Bridge coverage: **11 concepts bridged**, **29/82 guests** mention at least one curated concept (**59 mentions**) — Popper/método científico leads with 10 guests, then placebo (5), dopamina/recompensa (4), duplo-cego (4), meta-análise (4). The TF-IDF fallback reaches **82/82 guests** and **95 distinct theme episodes**.
- Curated concept patterns are too narrow for interview speech (only 29/82 guests), hence the keyword fallback; the fallback is lexical, not embedding-based, and includes noisy pairings. Both are exploration aids only — do not convert them into citation edges.
- Interview diarization leaves raw `SPEAKER_xx` labels (no host/guest mapping yet), so bridges are attributed at the interview/guest level, not per speaker claim. ASR hallucination filtering and the 45 s dedup window from `concept_lifelines.py` are reused.
- Theme extras without an episode number resolve to `extra-01`…`extra-06` through the catalog `file_id`; guards in tests cover this mapping.
- Static data (`data/`, `public/static-api/`, `dist/`, `dist-pages/`) is gitignored. Regenerate with:
  `PYTHONPATH=. .venv/bin/python -m indexer.interview_bridges`, then
  `PYTHONPATH=. .venv/bin/python -m indexer.build_interviews_catalog --transcripts-only`, then
  `PYTHONPATH=. .venv/bin/python -m indexer.export_static_site` and
  `VITE_BASE_PATH=/ VITE_STATIC_ONLY=1 npx vite build --outDir dist --emptyOutDir`.
  The local preview (cloudflared quick tunnel → `127.0.0.1:4173` serving `dist/`) picks up a rebuilt `dist/` without restarting the tunnel; hard-reload the browser if an older bundle is cached.
- Verification at the time of writing: `pytest -q` → **42 passed**; ESLint and `node --check` clean on touched JS; Vite build succeeds; the bridge panel rendered in headless Chromium with 11 concept chips, 6 guest nodes and 6 theme-episode nodes.

### Open items

- Deploy the updated static build and point production at the API/tunnel via `VITE_API_BASE`; the quick tunnel URL is temporary.
- Map `SPEAKER_xx` → Ken/Altay/guest for interviews if per-speaker attribution is needed for bridge claims.
- Evaluate embedding-based similarity (or manual review) to reduce noisy keyword bridges before surfacing more bridge pairings.
- The `--transcripts-only` flag is the low-cost way to update interview transcription status after future transcription runs.
