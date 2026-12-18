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
