import fs from "node:fs";
import path from "node:path";
import * as pagefind from "pagefind";

const STATIC_API_DIR = "public/static-api";
const EPISODES_DIR = path.join(STATIC_API_DIR, "episodes");
const OUT_DIR = "public/pagefind";

function esc(str) {
  return String(str || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function extractYear(pubDate) {
  const m = /\b(20\d{2})\b/.exec(String(pubDate || ""));
  return m ? m[1] : "";
}

/**
 * Privacy- and IP-safe Pagefind builder:
 * Indexes ONLY public episode metadata (title, topic cluster, concept labels,
 * bibliography & show-note references). ZERO raw full transcripts are written
 * to public/pagefind/, preventing bulk transcript scraping on static CDNs.
 */
async function main() {
  const t0 = Date.now();
  if (!fs.existsSync(EPISODES_DIR)) {
    throw new Error(`Missing ${EPISODES_DIR}. Run indexer.export_static_site first.`);
  }

  // Optional topic cluster labels from atlas.json
  const clusterByEp = new Map();
  const atlasPath = path.join(STATIC_API_DIR, "atlas.json");
  if (fs.existsSync(atlasPath)) {
    const atlas = JSON.parse(fs.readFileSync(atlasPath, "utf8"));
    for (const pt of atlas.points || []) {
      const k = String(pt.file_id ?? pt.episode_number ?? "");
      if (k && pt.cluster_label) clusterByEp.set(k, pt.cluster_label);
    }
  }

  fs.rmSync(OUT_DIR, { recursive: true, force: true });
  const { index, errors: createErrors } = await pagefind.createIndex({
    forceLanguage: "pt",
  });
  if (createErrors?.length) {
    throw new Error(`Pagefind createIndex errors: ${createErrors.join("; ")}`);
  }

  const files = fs
    .readdirSync(EPISODES_DIR)
    .filter((f) => f.endsWith(".json"))
    .sort();

  let epDocs = 0;
  let refDocs = 0;

  for (const fname of files) {
    const ep = JSON.parse(fs.readFileSync(path.join(EPISODES_DIR, fname), "utf8"));
    const fid = String(ep.file_id || fname.replace(/\.json$/, ""));
    const epNum = ep.episode_number != null ? String(ep.episode_number) : "";
    const nodeNum = ep.graph_node_id != null ? String(ep.graph_node_id) : epNum;
    const title = ep.title || `Naruhodo #${epNum || fid}`;
    const year = extractYear(ep.pub_date);
    const media = ep.media_url || "";
    const cluster = clusterByEp.get(fid) || clusterByEp.get(epNum) || "";

    // Short public metadata + concept labels + reference titles only (NO full transcript!)
    const conceptNames = Array.from(
      new Set((ep.concepts || []).map((c) => c.concept_label).filter(Boolean)),
    );
    const conceptSections = (ep.concepts || [])
      .slice(0, 8)
      .map((c, idx) => {
        const s = Math.round(Number(c.start_sec || 0));
        const e = Math.round(Number(c.end_sec || s + 45));
        const sp = String(c.speaker || "Altay").replace(/[^a-zA-Z0-9_-]/g, "") || "Altay";
        const snippet = String(c.excerpt || "").slice(0, 180);
        return `<h2 id="c-${idx}-${s}-${e}-${sp}">${esc(c.concept_label || title)}</h2><p>${esc(snippet)}</p>`;
      })
      .join("\n");

    const bibSummary = (ep.bibliography || [])
      .slice(0, 12)
      .map((b) => String(b.display_text || b.raw_note_text || "").slice(0, 140))
      .filter(Boolean)
      .join(" · ");

    const epHtml = `<!doctype html><html lang="pt"><head><title>${esc(title)}</title></head><body>
      <main data-pagefind-body data-pagefind-filter="kind:episode">
        <span data-pagefind-meta="kind" data-pagefind-ignore>episode</span>
        <span data-pagefind-meta="ep" data-pagefind-ignore>${esc(epNum)}</span>
        <span data-pagefind-meta="node" data-pagefind-ignore>${esc(nodeNum)}</span>
        <span data-pagefind-meta="year" data-pagefind-ignore>${esc(year)}</span>
        <span data-pagefind-meta="media" data-pagefind-ignore>${esc(media)}</span>
        <span data-pagefind-meta="cluster" data-pagefind-ignore>${esc(cluster)}</span>
        <h1>${esc(title)}</h1>
        ${cluster ? `<p>Tema: ${esc(cluster)}.</p>` : ""}
        ${conceptNames.length ? `<p>Conceitos: ${esc(conceptNames.join(", "))}.</p>` : ""}
        ${bibSummary ? `<p>Referências citadas: ${esc(bibSummary)}</p>` : ""}
        ${conceptSections}
      </main></body></html>`;

    const r1 = await index.addHTMLFile({
      url: `/ep/${encodeURIComponent(fid)}`,
      content: epHtml,
    });
    if (r1.errors?.length) throw new Error(r1.errors.join("; "));
    epDocs += 1;

    // Public show-note bibliography (1 HTML doc per episode)
    const refs = ep.bibliography || [];
    if (refs.length > 0) {
      const refSections = refs
        .map((r, idx) => {
          const txt = String(r.raw_note_text || r.display_text || "").slice(0, 320);
          const journal = r.work_metadata?.journal ? ` (${r.work_metadata.journal})` : "";
          return `<h2 id="r-${idx}">${esc(txt.slice(0, 95))}</h2><p>${esc(txt + journal)}</p>`;
        })
        .join("\n");

      const refHtml = `<!doctype html><html lang="pt"><head><title>${esc(title)}</title></head><body>
        <main data-pagefind-body data-pagefind-filter="kind:reference">
          <span data-pagefind-meta="kind" data-pagefind-ignore>reference</span>
          <span data-pagefind-meta="ep" data-pagefind-ignore>${esc(epNum)}</span>
          <span data-pagefind-meta="node" data-pagefind-ignore>${esc(nodeNum)}</span>
          <span data-pagefind-meta="year" data-pagefind-ignore>${esc(year)}</span>
          <h1>${esc(title)}</h1>
          ${refSections}
        </main></body></html>`;

      const r2 = await index.addHTMLFile({
        url: `/ref/${encodeURIComponent(fid)}`,
        content: refHtml,
      });
      if (r2.errors?.length) throw new Error(r2.errors.join("; "));
      refDocs += 1;
    }
  }

  const { errors: writeErrors } = await index.writeFiles({ outputPath: OUT_DIR });
  if (writeErrors?.length) {
    throw new Error(`Pagefind writeFiles errors: ${writeErrors.join("; ")}`);
  }
  await pagefind.close();

  const elapsed = ((Date.now() - t0) / 1000).toFixed(2);
  console.log(
    `[build_pagefind] SAFE MODE (0 raw transcripts): indexed ${epDocs} episodes + ${refDocs} bibliography docs into ${OUT_DIR} in ${elapsed}s`,
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
