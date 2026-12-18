import { apiFetch, graphUrl } from "../utils.js";

export class MethodologyView {
  constructor({ onNavigateTab }) {
    this.root = document.getElementById("methodologyContent");
    this.onNavigateTab = onNavigateTab;
    this.loaded = false;
    this.stats = {
      episodes: 487,
      hours: "332,4",
      words: "3,17 milhões",
      passagesTotal: 19026,
      passagesClean: 17171,
      boilerplateFiltered: 1855,
      references: 6181,
      uniqueWorks: 4444,
      enrichedPapers: 1311,
      citationsVerified: 1348,
      citationsCsvTotal: 1400,
      citationsAudio: 243,
      citationsUnverified: 52,
      bridges: 58,
      cocitationWorks: 36,
      cocitationPairs: 15,
      clusters: 10,
      concepts: 16,
      conceptMentions: 1573,
      altayShare: "64,5%",
      kenShare: "31,3%",
      interviews: 82,
      interviewHours: 131.7,
      interviewStart: "set/2023",
    };
  }

  async activate() {
    if (!this.loaded) {
      this._render();
      await this._hydrate();
    }
  }

  async _hydrate() {
    this.loaded = true;
    try {
      const [health, graph, sci, life, atlas, interviews] = await Promise.allSettled([
        apiFetch("/api/health"),
        apiFetch("/api/graph/layers"),
        apiFetch("/api/stats/science"),
        apiFetch("/api/lifelines"),
        apiFetch("/api/atlas"),
        apiFetch("/api/interviews"),
      ]);

      if (interviews.status === "fulfilled" && interviews.value?.available && interviews.value.summary) {
        const isum = interviews.value.summary;
        if (isum.total) this.stats.interviews = Number(isum.total);
        if (isum.total_hours != null) {
          this.stats.interviewHours = Number(isum.total_hours);
        }
        const my = /^(\d{4})-(\d{2})/.exec(String(isum.first_date || ""));
        if (my) {
          const months = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
          this.stats.interviewStart = `${months[Number(my[2]) - 1] || ""}/${my[1]}`;
        }
      }

      if (health.status === "fulfilled" && health.value?.status === "ok") {
        const h = health.value;
        if (h.recordings) this.stats.episodes = h.recordings;
        if (h.passages) this.stats.passagesClean = h.passages;
        if (h.references) this.stats.references = h.references;
      }

      if (graph.status === "fulfilled" && graph.value?.summary) {
        const s = graph.value.summary;
        const a = s.citations_audit || {};
        if (a.total_edges_csv) this.stats.citationsCsvTotal = a.total_edges_csv;
        const ver =
          (a.verified_both || 0) + (a.verified_notes_only || 0) + (a.verified_audio_only || 0);
        if (ver > 0) this.stats.citationsVerified = ver;
        if (a.discovered_missing != null) this.stats.citationsAudio = a.discovered_missing;
        if (a.unverified != null) this.stats.citationsUnverified = a.unverified;
        if (s.semantic_bridges != null) this.stats.bridges = s.semantic_bridges;
        if (s.cocitations_summary?.shared_works) {
          this.stats.cocitationWorks = s.cocitations_summary.shared_works;
        }
        if (s.cocitations_summary?.episode_pairs) {
          this.stats.cocitationPairs = s.cocitations_summary.episode_pairs;
        }
      }

      if (sci.status === "fulfilled" && sci.value?.available && sci.value.summary) {
        const ss = sci.value.summary;
        if (ss.unique_works) this.stats.uniqueWorks = ss.unique_works;
        if (ss.enriched_papers) this.stats.enrichedPapers = ss.enriched_papers;
      }

      if (life.status === "fulfilled" && life.value?.available && Array.isArray(life.value.concepts)) {
        this.stats.concepts = life.value.concepts.length;
        this.stats.conceptMentions = life.value.concepts.reduce(
          (acc, c) => acc + Number(c.total_mentions || 0),
          0,
        );
      }

      if (atlas.status === "fulfilled" && atlas.value?.available && Array.isArray(atlas.value.clusters)) {
        this.stats.clusters = atlas.value.clusters.length;
      }

      this._render();
    } catch {
      // Keep calibrated snapshot defaults if API is unavailable
    }
  }

  _render() {
    if (!this.root) return;
    const s = this.stats;
    const verifiedPct = ((s.citationsVerified / Math.max(1, s.citationsCsvTotal)) * 100)
      .toFixed(1)
      .replace(".", ",");

    this.root.innerHTML = `
      <header class="method-header">
        <h2>Como esta retrospectiva foi construída</h2>
        <p class="method-lead">
          Para transformar uma década do Naruhodo (2016–2026) em um arquivo pesquisável e verificável,
          combinamos transcrição alinhada por palavra, separação de vozes, busca híbrida, auditoria cruzada
          de citações e catalogação científica — sempre apontando direto para o segundo exato no áudio original.
        </p>

        <div class="method-kpi-strip" aria-label="Resumo técnico do acervo">
          <div class="method-kpi">
            <strong>${s.episodes}</strong>
            <span>episódios processados</span>
          </div>
          <div class="method-kpi">
            <strong>${s.hours}h</strong>
            <span>de áudio alinhado (${s.words} de palavras)</span>
          </div>
          <div class="method-kpi">
            <strong>${s.passagesClean.toLocaleString("pt-BR")}</strong>
            <span>passagens limpas indexadas</span>
          </div>
          <div class="method-kpi">
            <strong>${s.references.toLocaleString("pt-BR")}</strong>
            <span>referências bibliográficas extraídas</span>
          </div>
        </div>
      </header>

      <div class="method-layout">
        <nav class="method-toc" aria-label="Índice da metodologia">
          <p class="method-toc-title">NESTE DOCUMENTO</p>
          <a href="#m-acervo">Coleta e recorte do acervo</a>
          <a href="#m-transcricao">Transcrição e vozes</a>
          <a href="#m-busca">Busca híbrida e filtros</a>
          <a href="#m-citacoes">Rede de citações em 3 camadas</a>
          <a href="#m-mapa">Mapa visual, ciência e trilhas</a>
          <a href="#m-limites">Limitações e boas práticas</a>
          <a href="#m-legal">Aviso legal e direitos autorais</a>
          <a href="#m-fontes">Fontes e créditos</a>
        </nav>

        <div class="method-body">
          <section id="m-acervo" class="method-section">
            <h3>Coleta e recorte do acervo</h3>
            <p>
              O catálogo parte do feed RSS oficial do Naruhodo (Simplecast / B9), cobrindo de agosto de 2016
              a dezembro de 2026: <strong>${s.episodes} episódios temáticos</strong> (regulares <code>#1</code> a <code>#481</code>
              mais <code>6</code> episódios extras).
            </p>
            <ul class="method-list">
              <li><strong>O que ficou fora:</strong> as <strong>${s.interviews} entrevistas</strong> do spin-off <em>Naruhodo Entrevista</em> (${String(s.interviewHours).replace(".", ",")}h, desde ${s.interviewStart}) e as reprises foram excluídas para manter consistência na dinâmica entre Ken e Altay e no formato tradicional pergunta-resposta. As entrevistas aparecem em um <strong>capítulo separado na Retrospectiva</strong>, com metadados públicos do feed (convidado, área, bio, capa e áudio) e transcrições em uma camada própria, fora das métricas de vozes, citações, conceitos e busca dos ${s.episodes} episódios temáticos. As <strong>pontes convidado ↔ tema</strong> cruzam os conceitos falados nas entrevistas com as menções do acervo temático e são sempre <strong>relações sugeridas</strong> — nunca citações ou referências bibliográficas.</li>
              <li><strong>Notas oficiais preservadas:</strong> os textos HTML da descrição de cada episódio foram analisados separadamente para extrair títulos, links, DOIs e citações a episódios anteriores sem alterar os arquivos originais.</li>
            </ul>
            <div class="method-spec-line">Feed RSS oficial · ${s.episodes} episódios temáticos + ${s.interviews} entrevistas transcritas em camada separada · ${s.references.toLocaleString("pt-BR")} referências</div>
          </section>

          <section id="m-transcricao" class="method-section">
            <h3>Transcrição por palavra e identificação de vozes</h3>
            <p>
              Cada episódio foi transcrito em GPU com <strong>WhisperX (<code>large-v3</code> em FP16)</strong>,
              seguido de alinhamento forçado em português (<code>wav2vec2</code>) para registrar início e fim
              de cada palavra com precisão de frações de segundo.
            </p>
            <ul class="method-list">
              <li><strong>Separação de falantes:</strong> diarização automática (<code>pyannote/speaker-diarization-3.1</code>) com mapeamento dos perfis de voz para <strong>Altay de Souza</strong> e <strong>Ken Fujioka</strong> nos ${s.episodes} episódios (461 automáticos com alta confiança e 26 revisados).</li>
              <li><strong>Métricas de conversa:</strong> sobre os trechos alinhados calculamos tempo de fala (${s.altayShare} Altay vs. ${s.kenShare} Ken), velocidade média (palavras por minuto), duração anual e a barra visual de ritmo clicável.</li>
            </ul>
            <div class="method-spec-line">WhisperX large-v3 · Alinhamento wav2vec2 · pyannote 3.1</div>
          </section>

          <section id="m-busca" class="method-section">
            <h3>Busca híbrida e filtro de vinhetas</h3>
            <p>
              As transcrições foram agrupadas em <strong>${s.passagesTotal.toLocaleString("pt-BR")} passagens</strong>
              enriquecidas com título do episódio e locutor (<em>Contextual Retrieval</em>). Antes da indexação,
              <strong>${s.boilerplateFiltered.toLocaleString("pt-BR")} trechos</strong> de abertura padrão, recados de
              patrocinadores, chamadas de apoio e silêncios alucinados foram filtrados automaticamente, restando
              <strong>${s.passagesClean.toLocaleString("pt-BR")} passagens limpas</strong>.
            </p>
            <ul class="method-list">
              <li><strong>Sinal 1 — Palavra exata:</strong> índice invertido em <strong>SQLite FTS5 (BM25)</strong> com suporte a acentuação em português.</li>
              <li><strong>Sinal 2 — Afinidade semântica:</strong> vetores densos de 1.024 dimensões gerados com <code>intfloat/multilingual-e5-large</code>, permitindo achar ideias descritas com sinônimos ou perguntas cotidianas.</li>
              <li><strong>Fusão:</strong> os dois rankings são combinados via <em>Reciprocal Rank Fusion (RRF)</em>, retornando excertos curtos de áudio e referências das notas em paralelo.</li>
            </ul>
            <div class="method-spec-line">SQLite FTS5 / BM25 · multilingual-e5-large (1024d) · RRF híbrido</div>
          </section>

          <section id="m-citacoes" class="method-section">
            <h3>Auditoria das citações e conexões em 3 camadas</h3>
            <p>
              Partindo do grafo original criado por <strong>Patrick Natan</strong> (${s.citationsCsvTotal.toLocaleString("pt-BR")}
              citações registradas), separamos estritamente citações explícitas de afinidade temática:
            </p>
            <ul class="method-list">
              <li><strong>Camada 1 — Citações conferidas:</strong> cruzamento entre notas oficiais e menções faladas no áudio confirmou <strong>${s.citationsVerified.toLocaleString("pt-BR")} citações (${verifiedPct}%)</strong>, sinalizou ${s.citationsUnverified} não confirmadas e resgatou <strong>+${s.citationsAudio} citações ditas no áudio</strong> ausentes nas notas (como no <code>#467</code>, cujas notas haviam duplicado as do <code>#466</code>).</li>
              <li><strong>Camada 2 — Temas irmãos (sem citação):</strong> após centralização vetorial (<em>All-but-the-Top</em>) para remover o vocabulário comum do podcast, identificamos <strong>${s.bridges} pares</strong> altamente semelhantes que nunca se citaram diretamente.</li>
              <li><strong>Camada 3 — Mesmo estudo citado:</strong> normalização por DOI, PMID e título encontrou <strong>${s.cocitationWorks} obras compartilhadas</strong> ligando <strong>${s.cocitationPairs} pares</strong> de episódios.</li>
            </ul>
            <div class="method-spec-line">Auditoria áudio × notas · All-but-the-Top · 3 camadas independentes</div>
          </section>

          <section id="m-mapa" class="method-section">
            <h3>Mapa visual, ciência citada e trilhas de estudo</h3>
            <p>
              Para evitar o "novelo" clássico de grafos densos com mais de 1.600 conexões, o Mapa foi estruturado
              em três leituras complementares combinadas com análises temáticas e bibliométricas:
            </p>
            <ul class="method-list">
              <li><strong>Constelação &amp; Mapa de Temas:</strong> projeção 2D dos ${s.episodes} episódios com <strong>UMAP</strong>, agrupados em <strong>${s.clusters} grupos temáticos</strong> rotulados por TF-IDF sobre títulos, com expansão de centroides e solver de repulsão pura (<code>separateOverlaps</code>).</li>
              <li><strong>Catalogação científica:</strong> as <strong>${s.uniqueWorks.toLocaleString("pt-BR")} obras únicas</strong> foram cruzadas com a base aberta <strong>OpenAlex</strong>, enriquecendo <strong>${s.enrichedPapers.toLocaleString("pt-BR")} artigos científicos</strong> com periódico, área, ano e nível de evidência.</li>
              <li><strong>Ideias recorrentes &amp; Trilhas:</strong> rastreamento cronológico de <strong>${s.concepts} conceitos-chave</strong> (${s.conceptMentions.toLocaleString("pt-BR")} menções deduplicadas) e montagem dinâmica de playlists ordenadas do fundamento à síntese.</li>
            </ul>
            <div class="method-spec-line">UMAP + ${s.clusters} temas · Sigma WebGL (3 modos) · OpenAlex</div>
          </section>

          <section id="m-limites" class="method-section">
            <h3>Limitações e boas práticas de uso</h3>
            <p>
              Todo processamento automatizado em larga escala tem margens de erro. Por princípio, esta ferramenta
              trata os resultados como <strong>atalhos para a fonte original</strong>, nunca como substitutos dela:
            </p>
            <ul class="method-list">
              <li><strong>Transcrição e vozes:</strong> nomes próprios estrangeiros, termos técnicos raros ou falas sobrepostas podem ter pequenas imprecisões — por isso cada trecho traz o botão de reprodução no segundo exato.</li>
              <li><strong>Classificação científica:</strong> níveis de evidência e grupos temáticos são inferidos automaticamente dos metadados e títulos, servindo como guia exploratório.</li>
              <li><strong>Verificação na fonte:</strong> antes de citar uma fala ou artigo em trabalho acadêmico ou reportagem, confira sempre o áudio original do episódio e o estudo listado nas notas.</li>
            </ul>
            <div class="card-actions" style="margin-top:1rem">
              <button type="button" class="btn btn-primary btn-sm" data-method-nav="busca">Testar a busca</button>
              <button type="button" class="btn btn-secondary btn-sm" data-method-nav="grafo">Explorar o Mapa</button>
              <button type="button" class="btn btn-secondary btn-sm" data-method-nav="ciencia">Ver Ciência &amp; Temas</button>
            </div>
          </section>

          <section id="m-legal" class="method-disclaimer" aria-label="Aviso legal e direitos autorais">
            <h3>Aviso legal, direitos autorais e transparência de áudio</h3>
            <div class="method-disclaimer-grid">
              <div>
                <h4>Sem vínculo oficial e sem repostagem de áudio ou capas</h4>
                <p>
                  Esta página é uma homenagem independente, cultural e educacional aos 10 anos do podcast
                  <strong>Naruhodo!</strong>, sem vínculo oficial ou comercial com a <strong>B9</strong>,
                  <strong>Ken Fujioka</strong> ou <strong>Altay de Souza</strong>. <strong>Nenhum arquivo de áudio
                  nem ilustração de capa é hospedado, copiado ou redistribuído por este site</strong>: todo o player
                  e todas as capas de episódio carregam diretamente dos servidores oficiais do Naruhodo/B9 na
                  <strong>Simplecast</strong>, preservando os parâmetros do feed oficial para que cada reprodução
                  conte normalmente nas métricas de audiência dos criadores.
                </p>
              </div>
              <div>
                <h4>Uso restrito de excertos, proteção contra raspagem e respeito aos titulares</h4>
                <p>
                  As transcrições completas são mantidas apenas em índice interno privado para busca, alinhamento de
                  tempo e estatísticas agregadas — a interface exibe somente <strong>excertos curtos (≤240 caracteres)</strong>
                  com link imediato para ouvir a fala original (Lei nº 9.610/1998), combinados com <strong>limites por
                  IP, cota diária de excertos por episódio e bloqueio de raspadores automatizados</strong> para impedir
                  a reconstrução integral de episódios via buscas repetitivas. Caso os criadores ou detentores de
                  direitos desejem qualquer ajuste, crédito adicional ou remoção de conteúdo, o pedido será atendido prontamente.
                </p>
              </div>
            </div>
          </section>

          <section id="m-fontes" class="method-sources" aria-label="Fontes e créditos do projeto">
            <h3>Fontes, dados abertos e créditos</h3>
            <div class="method-sources-grid">
              <div class="method-source-item">
                <h4>Podcast &amp; Feed Oficial</h4>
                <ul>
                  <li><a href="https://www.b9.com.br/shows/naruhodo/" target="_blank" rel="noopener noreferrer">Naruhodo! — B9</a> (página oficial, notas de episódio e bibliografia)</li>
                  <li>Feed RSS oficial (Simplecast / B9) — origem direta dos streams de áudio, metadados e capas oficiais (ilustrações de <strong>Felipe Cruz</strong>)</li>
                  <li>Canal oficial no YouTube — links diretos preservados na ficha de cada episódio</li>
                </ul>
              </div>

              <div class="method-source-item">
                <h4>Grafo Base &amp; Ciência</h4>
                <ul>
                  <li><a href="https://github.com/PatrickNatan/naruhodo_graph" target="_blank" rel="noopener noreferrer">Patrick Natan — naruhodo_graph</a> (Licença ISC): grafo original (<code>nodes.csv</code> / <code>edges.csv</code>) preservado em <a href="${graphUrl()}">Mapa original</a></li>
                  <li><a href="https://openalex.org/" target="_blank" rel="noopener noreferrer">OpenAlex</a> (CC0): catálogo aberto para periódicos, disciplinas, anos e acesso aberto</li>
                </ul>
              </div>

              <div class="method-source-item">
                <h4>Modelos &amp; Stack Aberto</h4>
                <ul>
                  <li><strong>Áudio e fala:</strong> WhisperX (<code>large-v3</code>), <code>wav2vec2</code> (PT-BR) e <code>pyannote 3.1</code></li>
                  <li><strong>Busca e temas:</strong> SQLite FTS5 / <code>sqlite-vec</code>, <code>multilingual-e5-large</code>, UMAP e TF-IDF</li>
                  <li><strong>Interface:</strong> Sigma.js (WebGL), Graphology, Vite e FastAPI</li>
                </ul>
              </div>
            </div>
          </section>
        </div>
      </div>
    `;

    this.root.querySelectorAll("[data-method-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.onNavigateTab?.(btn.dataset.methodNav);
      });
    });

    this.root.querySelectorAll(".method-toc a[href^='#m-']").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        const target = this.root.querySelector(a.getAttribute("href"));
        target?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }
}
