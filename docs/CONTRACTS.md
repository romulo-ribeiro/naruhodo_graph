# Frozen Data, Artifact & API Contracts (Parallel Agent Coordination)

Every parallel track MUST respect these file ownership boundaries and artifact schemas so tracks integrate cleanly without merge conflicts.

## 1. Canonical Paths & Immutable Inputs
- `data/catalog_full.json` — 487 recordings (`file_id`: `"1"`..`"481"`, `"extra-01"`..`"extra-06"`, `number`: int|null, `kind`: `"regular"|"extra"`, `title`, `guid`, `pub_date`, `enclosure`, `duration_sec`).
- `data/rss_full_notes.json` — Raw RSS HTML show notes for all 487 recordings.
- `data/transcripts/whisperx-large-v3/{file_id}.json` — Immutable WhisperX transcripts (`file_id`, `number`, `guid`, `sha256`, `duration`, `segments[{start, end, text, speaker, words}]`).
- `public/data/nodes.csv` & `public/data/edges.csv` — Patrick Natan's baseline graph (do NOT break column compatibility or drop `transcricao_copiada`).

## 2. Direct Audio URL Helper Rule
Whenever serving or storing `media_url` for playback, strip Chartable redirect prefixes:
`https://chtbl.com/track/<id>/cdn.simplecast.com/...` -> `https://cdn.simplecast.com/...`
(Always keep original `enclosure` as `raw_enclosure_url` for provenance.)

## 3. Track-Owned Artifacts (JSON Contracts)

### Track A Outputs
1. `data/speaker_map.json`:
   ```json
   {
     "episodes": {
       "363": {
         "file_id": "363",
         "mapping": {"SPEAKER_00": "Altay de Souza", "SPEAKER_01": "Ken Fujioka"},
         "confidence": 0.95,
         "method": "intro_and_turn_stats",
         "needs_review": false
       }
     },
     "summary": {"total": 487, "high_confidence": 470, "needs_review": 17}
   }
   ```
2. `data/citations_audited.json`:
   ```json
   {
     "summary": {"total_edges_csv": 1401, "verified_both": 0, "verified_notes_only": 0, "verified_audio_only": 0, "unverified": 0, "discovered_missing": 0},
     "edges": [
       {
         "source_node": 363,
         "target_node": 159,
         "source_recording": "363",
         "status": "verified_both|verified_notes_only|verified_audio_only|unverified|discovered_missing",
         "in_edges_csv": true,
         "note_evidence": ["..."],
         "audio_evidence": [{"file_id": "363", "start_sec": 123.4, "end_sec": 135.2, "speaker": "Altay de Souza", "excerpt": "..."}]
       }
     ]
   }
   ```
3. `data/cocitations.json`:
   ```json
   {
     "summary": {"shared_works": 0, "episode_pairs": 0},
     "edges": [
       {
         "source_node": 159,
         "target_node": 363,
         "shared_count": 2,
         "shared_works": [{"canonical_key": "doi:...", "display_text": "...", "target_url": "..."}]
       }
     ]
   }
   ```

### Track B Outputs
1. `data/works_metadata.json`:
   ```json
   {
     "summary": {"total_unique_works": 0, "matched_doi": 0, "matched_pmid": 0, "matched_title": 0, "unmatched": 0},
     "works": {
       "doi:10.1007/s40519-018-0528-8": {
         "canonical_key": "doi:10.1007/s40519-018-0528-8",
         "match_method": "exact_doi|exact_pmid|title_match|unmatched",
         "openalex_id": "https://openalex.org/W...",
         "title": "...",
         "publication_year": 2018,
         "journal": "...",
         "authors": ["..."],
         "disciplines": ["Psychology"],
         "cited_by_count": 42,
         "is_oa": true,
         "evidence_tier": "meta_analysis|systematic_review|rct|observational|review|other",
         "episodes": ["160"]
       }
     }
   }
   ```
2. `data/science_stats.json`:
   ```json
   {
     "summary": {"total_references": 0, "unique_works": 0, "enriched_papers": 0},
     "top_journals": [{"name": "...", "count": 0}],
     "top_disciplines": [{"name": "...", "count": 0}],
     "top_authors": [{"name": "...", "count": 0}],
     "recency_histogram": [{"age_bucket": "0-2y", "count": 0}],
     "evidence_tiers": [{"tier": "meta_analysis", "label": "Meta-análise", "count": 0}],
     "papers_per_year": [{"year": 2018, "count": 0}]
   }
   ```

### Track C Outputs
1. `data/concept_lifelines.json`:
   ```json
   {
     "concepts": [
       {
         "id": "aristotle_four_causes",
         "label": "4 Causas de Aristóteles",
         "category": "epistemologia",
         "total_mentions": 0,
         "episodes_count": 0,
         "mentions": [
           {"file_id": "160", "episode_number": 160, "graph_node_id": 159, "episode_title": "...", "pub_year": 2018, "start_sec": 1767.0, "end_sec": 1790.0, "speaker": "Altay de Souza", "excerpt": "...", "media_url": "..."}
         ]
       }
     ]
   }
   ```
2. `data/speaker_dynamics.json`:
   ```json
   {
     "summary": {"episodes_analyzed": 0, "overall_altay_share": 0.0, "overall_ken_share": 0.0, "avg_wpm_altay": 0.0, "avg_wpm_ken": 0.0},
     "by_year": [{"year": 2016, "episodes": 0, "avg_duration_min": 0.0, "altay_share": 0.0, "ken_share": 0.0}],
     "catchphrases": [{"id": "ilustrissimo", "label": "Ilustríssimo ouvinte", "total": 0, "samples": [{"file_id": "250", "start_sec": 12.0, "excerpt": "..."}]}],
     "episodes": {
       "363": {
         "file_id": "363",
         "duration_sec": 3250.0,
         "altay_share": 0.82,
         "ken_share": 0.16,
         "other_share": 0.02,
         "wpm_altay": 165.0,
         "wpm_ken": 148.0,
         "turn_count": 120,
         "rhythm_strip": [{"bin": 0, "start_sec": 0.0, "end_sec": 65.0, "speaker": "Ken"}]
       }
     }
   }
   ```

### Track D Outputs (Post-487 Colab GPU Burst)
1. `data/enriched/{file_id}.json` — Contextual Retrieval search headers + mechanism keywords per passage.
2. `data/naruhodo_full.db` — Full 487-episode SQLite (`FTS5` + `sqlite-vec`) DB.
3. `data/related_episodes_full.json` — Uncited thematic bridges (`edges[{source_node, target_node, ep_a, ep_b, combined_score, bridges[{cosine_sim, passage_a, passage_b}]}]`).
4. `data/atlas_episodes.json` & `data/topics_over_time.json` — 2D UMAP coordinates + HDBSCAN topic clusters + 2016–2026 Theme River series.

## 4. Extended FastAPI Contract (`search/api.py`, Track E)
All endpoints MUST degrade gracefully (`{"available": false, ...}` or pilot fallback) when a Track D full-archive file is not yet built:
- `GET /api/health`
- `GET /api/search?q=&mode=hybrid|lexical|vector&speaker=&limit=10`
- `GET /api/work?key=...` (enriched with `works_metadata.json` when present)
- `GET /api/recording/{file_id}` (recording metadata, speakers, outgoing/incoming audited citations, uncited bridges, shared-paper neighbors, rhythm strip, bibliography)
- `GET /api/graph/layers` (`nodes`, `citations`, `semantic_bridges`, `cocitations` — toggleable layers for `Grafo Auditado`)
- `GET /api/atlas` (`atlas_episodes.json` + `topics_over_time.json`, with optional `?q=` live search highlight IDs)
- `GET /api/stats/science` (`science_stats.json`)
- `GET /api/stats/dynamics` (`speaker_dynamics.json` summary + `by_year` + `catchphrases`)
- `GET /api/lifelines` (`concept_lifelines.json`)
- `GET /api/trilha?q=&max_clips=6` (deterministic study playlist of sequenced 1–3 min clips + deduplicated reading list)
