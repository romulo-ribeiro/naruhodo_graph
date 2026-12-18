# Naruhodo passage search implementation plan

> For agentic workers: use superpowers:executing-plans to implement this plan task by task. Check off steps as evidence becomes available.

**Goal:** Search ordinary Naruhodo recordings in Portuguese, hear the matching discussion, follow a reading lead, and explore the episode's citation neighborhood.

**Architecture:** A local CocoIndex job writes source-backed evidence to Postgres. A local search API combines lexical and multilingual vector retrieval. A new Vite landing page links to the existing graph, which remains independently usable.

**Tech stack:** Python, CocoIndex, PostgreSQL with pgvector, a multilingual passage encoder, Vite and the existing vanilla JavaScript graph.

## Global constraints

- Keep Patrick's citation edges and their meaning intact. Suggested matches never become citation edges automatically.
- Exclude interviews. Preserve one record per recording, including its own audio and bibliography. Make the graph node optional.
- Start with 20 regular recordings. Include #159, #160 and #363 and select the rest across dates and topics before evaluating.
- Implement in a separate checkout of the fork. The planning workspace's origin points to a different project.
- Run the pilot locally. Upstream's static hosting can serve the graph but cannot run the Python search service.

## 1. Establish the corpus and expected answers

- [ ] Fork PatrickNatan/naruhodo_graph, record the upstream commit, run npm ci and npm run build, and smoke-test selecting an episode and its neighbors.
- [ ] Add indexer/catalog.py and tests/fixtures/catalog.json. Store feed GUID, episode number, title, show-note URL, media URL and optional graph node ID. Reconcile with public/data/nodes.csv. Test that #160 maps to node 159 and its own recording, #363 maps to 363, and a titled interview is excluded even if its number collides with a regular episode.
- [ ] In eval/queries.json record the query “metodologias de mudança de hábitos”. Listen to the exact media asset chosen for #363 and record the start/end of the Stories discussion. Copy the actual #160 note entry and its source link. Record the linked work URL separately when available. Establish these expectations independently of the search output.
- [ ] Add paraphrases and unrelated queries with manually judged examples. Reserve several for evaluation after tuning. Do not use episode numbers or expected answers in the ranking logic.

## 2. Index passages and references independently

- [ ] For each recording, seek a Portuguese transcript or caption file supplied by the Naruhodo team for the released edit. Record its provider, review status, version and matching media. Preserve the supplied wording verbatim. If timing is absent, align the text to that recording and check playback by ear. Track missing originals explicitly and index available publisher notes independently. Any fallback transcription is a derivative with its own provenance; verify excerpts against the released audio before displaying them as quotations.
- [ ] Merge neighboring segments into passages around 60–120 seconds with one segment of overlap. Preserve segment offsets so playback can begin at the matching sentence. Remove repeated promotions from search and retain links to the original source.
- [ ] Parse references from the notes, retaining raw entry text and source URL. Use DOI or normalized target URL for deduplication. Keep uncertain references separately and label them as listed in the notes.
- [ ] Define the shared record in indexer/schema.sql: evidence ID, recording ID, kind (passage or reference), source URL, display text, optional target URL, optional time bounds, Portuguese text-search vector and embedding. Use stable evidence IDs and replace stale rows when an input changes.
- [ ] Pin one Portuguese-capable multilingual encoder and preprocessing configuration for both indexing and queries. In tests/test_index.py verify that re-running unchanged input duplicates nothing and that editing notes updates references without retranscribing audio.

## 3. Retrieve and explain matches

- [ ] Implement GET /api/search?q= in search/api.py. For each evidence kind retrieve lexical and cosine candidates, then combine the two ordered lists by reciprocal rank fusion. Collapse overlapping passage hits from the same recording. Return separate ordered passage and reference lists.
- [ ] Each hit returns episode number/title, graph node ID when present, exact stored excerpt, evidence kind and source link. Passage hits include media and time bounds. Reference hits include the original note entry and target link when available.
- [ ] In tests/test_search.py cover accents, paraphrases, blank query, missing timestamps on references, and source attribution. Run python -m pytest tests/test_index.py tests/test_search.py. Compare lexical-only and hybrid ranks on the same pilot corpus before choosing ranking parameters.

## 4. Make search the landing experience

- [ ] Move the original graph entry HTML to grafo.html, retain its DOM and script, and configure vite.config.js to build both HTML entries. Add a Portuguese search form and results to index.html and search.js. Use the Vite base path for links so the fork works under a repository subpath.
- [ ] Label results “Trecho do episódio” and “Referência nas notas”. Passage actions play the indexed media at the matched time. Reference actions open the source notes or linked work. Provide loading, empty and service-unavailable states, with graph navigation available from each.
- [ ] Open grafo.html?episodio=159 for #160 and call the graph's existing focus behavior after graph data loads. Verify direct graph access, title lookup, highlighting, ranking and CSV export. Keep the original CSVs byte-identical.
- [ ] Run npm run lint and npm run build. Serve the production build with the local API and verify a result click, actual playback time, source links and graph focus on desktop and mobile widths.

## 5. Acceptance and decision to scale

- [ ] Run the unmodified habits query against all 20 pilot recordings. Require the verified #363 passage in the first three passage results and the #160 reading lead in the first three reference results. Listen from the returned timestamp and verify the displayed excerpt by ear. Confirm the #160 link opens its own notes and its graph action focuses #159.
- [ ] Log pilot corpus coverage, ingestion failures, processing time, and top-three hit rates for the held-out questions. Compare with the lexical-only baseline. If retrieval misses, diagnose transcript coverage, chunking and candidate ranking separately before changing the model.
- [ ] Document local startup, ingestion and evaluation commands in the fork README. Record actual performance and costs before proposing full-archive indexing or public hosting.

## Source baseline

- [Patrick Natan's repository at the inspected commit](https://github.com/PatrickNatan/naruhodo_graph/tree/29c6b78)
- [CocoIndex podcast pipeline](https://cocoindex.io/docs/examples/podcast-to-knowledge-graph/)
- [Recording for #363](https://www.youtube.com/watch?v=908qoFZG8rY)
- [Published notes for #160](https://podcasts.apple.com/pt/podcast/naruhodo-160-a-ci%C3%AAncia-consegue-explicar-tudo-parte-2-de-2/id1146613549?i=1000424558441)
