// Semantic Layer Chat-Client – spricht ausschließlich mit dem Agent-Service (/api -> agent:8080)
const API = window.AGENT_API || "/api";

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const res = await fetch(API + path, { headers: { "Content-Type": "application/json" }, ...opts });
  const text = await res.text();
  if (!res.ok) {
    let detail = text;
    try { detail = JSON.parse(text).detail ?? text; } catch {}
    throw new Error(`${res.status}: ${typeof detail === "string" ? detail : JSON.stringify(detail)}`);
  }
  try { return JSON.parse(text); } catch { return text; }
}

// ------------------------------------------------------------------ tabs & health
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${btn.dataset.view}`));
    if (btn.dataset.view === "chat") $("#question").focus();
  })
);

async function loadHealth() {
  const el = $("#health");
  try {
    const h = await api("/health");
    el.innerHTML = Object.entries(h)
      .map(([k, v]) => `<span title="${esc(v)}"><span class="dot" style="background:var(${v === "ok" ? "--ok" : "--danger"})"></span>${esc(k)}</span>`)
      .join("");
  } catch (e) {
    el.innerHTML = `<span><span class="dot" style="background:var(--danger)"></span>agent offline</span>`;
  }
}

// ------------------------------------------------------------------ meta-katalog
const catalogState = { catalog: null, selected: null, query: "", mode: "cube" };

const memberKind = (m) => (m.kind === "measure" ? "measure" : m.type === "time" ? "time" : "dimension");

function allMembers(cube) {
  return [...cube.measures, ...cube.dimensions, ...cube.segments];
}

function matches(text, q) {
  return String(text ?? "").toLowerCase().includes(q);
}

function renderCubeList() {
  const { catalog, selected } = catalogState;
  const q = catalogState.query.trim().toLowerCase();
  const list = $("#cube-list");
  if (!catalog) return;

  list.innerHTML = catalog.cubes
    .map((c) => {
      const hits = q ? allMembers(c).filter((m) => matches(m.name, q) || matches(m.title, q) || matches(m.description, q)) : [];
      const cubeHit = !q || matches(c.name, q) || matches(c.title, q) || matches(c.description, q);
      if (!cubeHit && hits.length === 0) return "";
      return `
        <div class="cube-item ${c.name === selected && catalogState.mode === "cube" ? "active" : ""}" data-cube="${esc(c.name)}">
          <div class="name">${esc(c.name)}</div>
          <div class="counts">${c.measures.length} Measures · ${c.dimensions.length} Dimensions · ${c.joins.length} Joins</div>
          ${hits.length ? `<div class="hits">${hits.slice(0, 8).map((m) => `<span><span class="badge ${memberKind(m)}">${memberKind(m)}</span> <span class="member-name">${esc(m.name.split(".")[1])}</span></span>`).join("")}</div>` : ""}
        </div>`;
    })
    .join("") || `<div class="muted" style="padding:8px">Keine Treffer</div>`;

  list.querySelectorAll(".cube-item").forEach((el) =>
    el.addEventListener("click", () => selectCube(el.dataset.cube))
  );
}

function selectCube(name) {
  catalogState.selected = name;
  catalogState.mode = "cube";
  renderCubeList();
  renderCubeDetail();
}

function inboundJoins(name) {
  return catalogState.catalog.cubes.flatMap((c) =>
    c.joins.filter((j) => j.target === name).map((j) => ({ ...j, source: c.name }))
  );
}

function memberTable(members, q) {
  if (!members.length) return `<div class="muted">–</div>`;
  return `
    <div class="table-wrap"><table>
      <thead><tr><th>Name</th><th>Typ</th><th>Titel</th><th>SQL</th><th>Beschreibung</th></tr></thead>
      <tbody>${members
        .map((m) => {
          const hl = q && (matches(m.name, q) || matches(m.title, q)) ? "hl" : "";
          const type = m.kind === "measure" ? m.agg_type : m.type;
          return `<tr class="${hl}">
            <td><span class="member-name" title="Klicken zum Kopieren">${esc(m.name)}</span>${m.primary_key ? ' <span class="badge dimension">PK</span>' : ""}${m.visible ? "" : ' <span class="muted">(hidden)</span>'}</td>
            <td><span class="badge ${memberKind(m)}">${esc(type)}</span></td>
            <td>${esc(m.title)}</td>
            <td><code>${esc(m.sql ?? "")}</code></td>
            <td>${m.description ? esc(m.description) : '<span class="muted">–</span>'}</td>
          </tr>`;
        })
        .join("")}</tbody>
    </table></div>`;
}

function renderCubeDetail() {
  const cube = catalogState.catalog?.cubes.find((c) => c.name === catalogState.selected);
  const el = $("#catalog-detail");
  if (!cube) { el.innerHTML = `<div class="muted">Cube auswählen</div>`; return; }
  const q = catalogState.query.trim().toLowerCase();
  const inbound = inboundJoins(cube.name);

  el.innerHTML = `
    <h1>${esc(cube.name)}</h1>
    <div class="sub">${cube.description ? esc(cube.description) : "Keine Beschreibung"} · Datei <code>${esc(cube.file ?? "?")}</code></div>

    <h3>Quelle</h3>
    <pre class="block">${esc(cube.source_sql)}</pre>

    <h3>Beziehungen</h3>
    ${cube.joins.length + inbound.length === 0 ? '<div class="muted">–</div>' : `
    <div class="table-wrap"><table>
      <thead><tr><th>Richtung</th><th>Cube</th><th>Beziehung</th><th>Join-Bedingung</th></tr></thead>
      <tbody>
        ${cube.joins.map((j) => `<tr><td>ausgehend →</td><td><span class="join-link" data-cube="${esc(j.target)}">${esc(j.target)}</span></td><td>${esc(j.relationship)}</td><td><code>${esc(j.sql)}</code></td></tr>`).join("")}
        ${inbound.map((j) => `<tr><td>← eingehend</td><td><span class="join-link" data-cube="${esc(j.source)}">${esc(j.source)}</span></td><td>${esc(j.relationship)}</td><td><code>${esc(j.sql)}</code></td></tr>`).join("")}
      </tbody>
    </table></div>`}

    <h3>Measures (${cube.measures.length})</h3>
    ${memberTable(cube.measures, q)}

    <h3>Dimensions (${cube.dimensions.length})</h3>
    ${memberTable(cube.dimensions, q)}

    ${cube.segments.length ? `<h3>Segments (${cube.segments.length})</h3>${memberTable(cube.segments, q)}` : ""}
  `;

  el.querySelectorAll(".join-link").forEach((a) => a.addEventListener("click", () => selectCube(a.dataset.cube)));
  el.querySelectorAll(".member-name").forEach((n) =>
    n.addEventListener("click", () => navigator.clipboard?.writeText(n.textContent))
  );
}

async function showCatalogText(kind) {
  catalogState.mode = kind;
  renderCubeList();
  const el = $("#catalog-detail");
  if (kind === "raw") {
    el.innerHTML = `<h1>Katalog (JSON)</h1><div class="sub">Normalisierte Antwort von <code>GET /catalog</code></div><pre class="block">${esc(JSON.stringify(catalogState.catalog, null, 2))}</pre>`;
  } else {
    const text = await api("/catalog/prompt");
    el.innerHTML = `<h1>LLM-Sicht</h1><div class="sub">So sieht der Agent den Katalog im System-Prompt</div><pre class="block">${esc(text)}</pre>`;
  }
}

async function loadCatalog(refresh = false) {
  const el = $("#catalog-detail");
  try {
    catalogState.catalog = await api(`/catalog${refresh ? "?refresh=true" : ""}`);
    if (!catalogState.selected || !catalogState.catalog.cubes.some((c) => c.name === catalogState.selected)) {
      catalogState.selected = catalogState.catalog.cubes[0]?.name;
    }
    renderCubeList();
    renderCubeDetail();
  } catch (e) {
    el.innerHTML = `<div class="msg assistant error">Katalog konnte nicht geladen werden: ${esc(e.message)}</div>`;
  }
}

$("#catalog-search").addEventListener("input", (e) => {
  catalogState.query = e.target.value;
  renderCubeList();
  if (catalogState.mode === "cube") renderCubeDetail();
});
$("#catalog-refresh").addEventListener("click", () => loadCatalog(true));
$("#catalog-prompt").addEventListener("click", () => showCatalogText("prompt"));
$("#catalog-raw").addEventListener("click", () => showCatalogText("raw"));

// ------------------------------------------------------------------ chat
const history = []; // {role, content} – nur Text, für Rückfragen

const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));

function miniMarkdown(text) {
  const lines = esc(text).split("\n");
  let html = "", inList = false;
  for (let i = 0; i < lines.length; i++) {
    // Markdown-Tabelle: Kopfzeile + |---|-Trenner
    if (/^\s*\|/.test(lines[i]) && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1] ?? "") && lines[i + 1].includes("-")) {
      if (inList) { html += "</ul>"; inList = false; }
      const head = cells(lines[i]);
      i += 2;
      const body = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) body.push(cells(lines[i++]));
      i--;
      html += `<div class="table-wrap"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead>`
        + `<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      continue;
    }
    const line = inline(lines[i]);
    const li = line.match(/^\s*[-*]\s+(.*)$/);
    if (li) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${li[1]}</li>`;
      continue;
    }
    if (inList) { html += "</ul>"; inList = false; }
    if (line.trim()) html += `<p>${line}</p>`;
  }
  return html + (inList ? "</ul>" : "");
}

function dataTable(rows) {
  if (!rows?.length) return `<div class="muted">Keine Zeilen</div>`;
  const cols = Object.keys(rows[0]);
  const isNum = (v) => v !== null && v !== "" && !isNaN(Number(v));
  const fmt = (v) => (isNum(v) && String(v).includes(".") ? Number(v).toLocaleString("de-DE", { maximumFractionDigits: 2 }) : esc(v));
  return `<div class="table-wrap"><table>
    <thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td class="${isNum(r[c]) ? "num" : ""}">${fmt(r[c])}</td>`).join("")}</tr>`).join("")}</tbody>
  </table></div>`;
}

function addMessage(cls, html) {
  $(".empty")?.remove();
  const el = document.createElement("div");
  el.className = `msg ${cls}`;
  el.innerHTML = html;
  $("#messages").appendChild(el);
  el.scrollIntoView({ behavior: "smooth", block: "end" });
  return el;
}

function renderAnswer(r) {
  const results = r.results.map((res, i) => `
    <details ${i === r.results.length - 1 ? "open" : ""}>
      <summary>Cube-Query ${r.results.length > 1 ? i + 1 : ""} · ${res.data.length} Zeilen</summary>
      <pre class="block">${esc(JSON.stringify(res.query, null, 2))}</pre>
      ${dataTable(res.data)}
      ${res.sql ? `<details><summary>Von Cube generiertes SQL</summary><pre class="block">${esc(res.sql)}</pre></details>` : ""}
    </details>`).join("");

  const steps = r.steps.length ? `
    <details>
      <summary>Agent-Schritte (${r.steps.length} Tool-Aufrufe)</summary>
      ${r.steps.map((s) => `
        <div class="step ${s.error || /^(Invalid|Cube error)/.test(s.result ?? "") ? "err" : ""}">
          <span class="tool">${esc(s.tool)}</span>
          <pre class="block">${esc(JSON.stringify(s.arguments, null, 2))}</pre>
          <pre class="block">${esc((s.result ?? "").slice(0, 1500))}</pre>
        </div>`).join("")}
    </details>` : "";

  const tokens = r.token_usage?.total_tokens;
  return `
    <div class="answer">${miniMarkdown(r.answer)}</div>
    ${results}
    ${steps}
    <div class="meta">
      <span>${esc(r.model)}</span>
      <span>${r.duration_s}s</span>
      ${tokens ? `<span>${tokens} Tokens</span>` : ""}
      <span>exit: ${esc(r.exit_reason)}</span>
    </div>`;
}

async function ask(question) {
  addMessage("user", esc(question));
  const pending = addMessage("assistant", `<span class="typing">Agent übersetzt die Frage in eine Cube-Query …</span>`);
  $("#send").disabled = true;
  try {
    const r = await api("/chat", {
      method: "POST",
      body: JSON.stringify({ question, model: $("#model").value, history }),
    });
    pending.innerHTML = renderAnswer(r);
    history.push({ role: "user", content: question }, { role: "assistant", content: r.answer });
  } catch (e) {
    pending.classList.add("error");
    pending.textContent = `Fehler: ${e.message}`;
  } finally {
    $("#send").disabled = false;
    pending.scrollIntoView({ behavior: "smooth", block: "end" });
  }
}

$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("#question").value.trim();
  if (!q) return;
  $("#question").value = "";
  ask(q);
});
$("#question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});
document.querySelectorAll(".example").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));

async function loadModels() {
  try {
    const { models, default: def } = await api("/models");
    $("#model").innerHTML = models.map((m) => `<option ${m === def ? "selected" : ""}>${esc(m)}</option>`).join("");
  } catch {}
}

loadHealth();
loadModels();
loadCatalog();
setInterval(loadHealth, 30000);
