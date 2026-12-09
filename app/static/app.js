// D&D 2024 Rules Assistant front end: chat with a local model and inspect its sources.
const token = document.querySelector('meta[name="token"]').content;
const $ = (id) => document.getElementById(id);
const els = {
  status: $("status"), modelName: $("model-name"), messages: $("messages"), welcome: $("welcome"),
  using: $("using"), setup: $("setup"), composer: $("composer"), composerNote: $("composer-note"), input: $("input"), send: $("send"),
  reasoning: $("reasoning"), length: $("length"), layout: $("layout"), reader: $("reader"), readerBody: $("reader-body"),
  search: $("search"), searchForm: $("search-form"), dialog: $("models"), modelsList: $("models-list"),
  modelsIntro: $("models-intro"), announce: $("announce"), libraryBtn: $("library-btn"),
};
let state = null;          // last /api/status
let currentModel = null;   // Ollama name of the model answering
let conversation = null;
let busy = null;           // AbortController while an answer streams
let pollTimer = null;
let readerRequest = 0;     // ignore stale article loads
let lastFocus = null;      // where focus returns when the reader closes
const narrow = () => window.matchMedia("(max-width: 820px)").matches;

class StaleTab extends Error {}

async function api(path, opts = {}) {
  const resp = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", "X-Token": token, ...opts.headers } });
  if (resp.status === 403) { showStale(); throw new StaleTab("stale"); }
  return resp;
}
function showStale() {
  if ($("stale")) return;
  document.body.insertAdjacentHTML("afterbegin", `<div id="stale" class="banner" role="alert">The assistant was restarted.
    <button type="button" class="primary" onclick="location.reload()">Reload this page</button></div>`);
}
// Kept per settings folder: a dev copy's fresh profile (bin/dev --fresh) starts without the normal copy's choices.
const profile = document.querySelector('meta[name="profile"]')?.content || "";
const stored = (key) => (profile && !profile.startsWith("{{") ? `${profile}:${key}` : key);
function remember(key, value) { try { localStorage.setItem(stored(key), value); } catch { /* private window */ } }
function recall(key) { try { return localStorage.getItem(stored(key)); } catch { return null; } }
function announce(text) { els.announce.textContent = ""; setTimeout(() => { els.announce.textContent = text; }, 50); }

// Server-sent events from a POST response body (": tick" heartbeat lines are ignored).
async function* events(resp) {
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      for (const line of block.split("\n")) if (line.startsWith("data: ")) yield JSON.parse(line.slice(6));
    }
  }
}

// ---------- Markdown: escape everything, then render a small safe subset ----------
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
function linkify(text) {  // escaped text with its web addresses as links (they open in the browser)
  return esc(text).replace(/https:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
}
function inline(s) {
  return s
    .replace(/(`[^`]+`)|&lt;br\s*\/?&gt;/gi, (match, code) => code || "<br>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, "$1");
}
function md(src) {
  let html = "", list = null, para = [], code = null;
  const flush = () => { if (para.length) { html += "<p>" + inline(para.join("<br>")) + "</p>"; para = []; } };
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const line of esc(src).split("\n")) {
    if (line.trim().startsWith("```")) {
      if (code) { html += "<pre><code>" + code.join("\n") + "</code></pre>"; code = null; }
      else { flush(); close(); code = []; }
      continue;
    }
    if (code) { code.push(line); continue; }
    let m;
    if ((m = line.match(/^(#{1,6})\s+(.*)/))) {
      flush(); close();
      const level = Math.min(m[1].length + 2, 6);
      html += `<h${level}>${inline(m[2])}</h${level}>`;
    } else if ((m = line.match(/^\s*[-*•]\s+(.*)/))) {
      flush();
      if (list !== "ul") { close(); html += "<ul>"; list = "ul"; }
      html += "<li>" + inline(m[1]) + "</li>";
    } else if ((m = line.match(/^\s*(\d+)[.)]\s+(.*)/))) {
      flush();
      if (list !== "ol") { close(); html += `<ol start="${m[1]}">`; list = "ol"; }
      html += "<li>" + inline(m[2]) + "</li>";
    } else if (!line.trim()) {
      flush(); close();
    } else if (list && /^\s{2,}\S/.test(line)) {
      html = html.replace(/<\/li>$/, "<br>" + inline(line.trim()) + "</li>");
    } else {
      close(); para.push(line);
    }
  }
  if (code) html += "<pre><code>" + code.join("\n") + "</code></pre>";
  flush(); close();
  return html;
}

// ---------- status, models, first-run setup ----------
const nameOf = (model) => (state?.models.find((m) => m.model === model)?.name) || model || "none yet";
const jobFor = (key) => state?.downloads.find((d) => d.key === key);
const activeJobs = () => (state?.downloads || []).filter((d) => ["starting", "downloading", "unpacking"].includes(d.status));
const isReady = () => state && state.ollama && state.models.length;
const isLoaded = (model) => !!model && (state?.loaded || []).includes(model.replace(/:latest$/, ""));

async function loadStatus() {
  try {
    state = await (await api("/api/status")).json();
  } catch (err) {
    if (err instanceof StaleTab) return;
    setStatus("off", "The assistant has stopped. Open it again to continue.");
    return;
  }
  const installed = state.models.map((m) => m.model);
  if (!installed.includes(currentModel)) {
    const saved = recall("model");
    const before = currentModel;
    currentModel = installed.includes(saved) ? saved : state.default_model;
    if (currentModel && currentModel !== before) warm(currentModel);
  }
  renderStatus();
  showModel();
  renderSetup();
  if (els.dialog.open) renderModels();
  if (libraryDialog.open) renderLibrary();
  renderReaderLibrary();
  renderLibraryControls();
  renderVersion();
  renderUpdates();
  schedulePoll();
}

function renderLibraryControls() {
  els.libraryBtn.hidden = !state.library && !state.my_files?.ready;
  $("library-install-btn").hidden = !!state.library;
}

function schedulePoll() {
  clearTimeout(pollTimer);
  const quick = activeJobs().length || state?.setup || state?.warming.length || state?.ollama_starting || !state?.ollama;
  pollTimer = setTimeout(loadStatus, quick ? 1500 : isReady() ? 15000 : 6000);
}

function setStatus(kind, html) {
  els.status.innerHTML = `<span class="dot ${kind}"></span>${html}`;
}

function renderStatus() {
  const s = state;
  if (s.setup) {
    setStatus("warn", `Setting up: ${setupSteps(s).pct}% downloaded`);
  } else if (!s.ollama) {
    setStatus(s.ollama_installed ? "warn" : "off", s.ollama_installed
      ? (s.ollama_starting ? "Starting the AI engine…"
        : `The AI engine (Ollama) isn't running · <button class="link" type="button" id="status-start">Start it</button>`)
      : "Setup not finished: the AI engine is needed");
  } else if (!s.models.length) {
    setStatus("warn", "Setup not finished: needs an AI model");
  } else if (!s.library) {
    setStatus("warn", s.my_files?.ready ? "Local AI ready · personal references available"
      : "Local AI ready · no rules library installed");
  } else if (s.warming.includes(currentModel)) {
    setStatus("warn", `Getting ${esc(nameOf(currentModel))} ready…`);
  } else {
    const mine = s.my_files?.ready ? ` + ${s.my_files.ready.toLocaleString()} of your files` : "";
    setStatus("on", `Local AI and reference library ready · <button class="link" type="button" id="status-library"
      title="Switch libraries or move the library">${s.library.articles.toLocaleString()} articles</button>${mine}`);
  }
  const libraryUpdate = s.update?.library;
  const updateButton = $("library-update-btn");
  updateButton.hidden = !libraryUpdate;
  if (libraryUpdate) {
    updateButton.textContent = `Library update available (${sizeText(libraryUpdate.gb)})`;
    updateButton.title = `${libraryUpdate.label} · version ${libraryUpdate.version}`;
    updateButton.disabled = activeJobs().some((job) => job.key.startsWith("library:") || job.key === "library-move");
  }
}

function showModel() {
  const entry = state?.catalog.find((c) => c.model === currentModel && c.installed);
  els.modelName.textContent = nameOf(currentModel);
  els.using.hidden = !currentModel;
  if (currentModel) {
    els.using.innerHTML = `Answering with <strong>${esc(nameOf(currentModel))}</strong>`
      + (entry ? ` by ${esc(entry.maker)}. ${esc(entry.blurb)}` : ".")
      + ` <button class="ghost" type="button" id="change-model">Change model</button>`;
    $("change-model").onclick = openModels;
  }
}

function warm(model) {
  if (model) api("/api/warm", { method: "POST", body: JSON.stringify({ model }) }).then(loadStatus).catch(() => {});
}

// A second click confirms. (A browser confirm box looks out of place in the app window: "127.0.0.1 says".)
function confirmClick(btn, prompt) {
  if (!btn || btn.dataset.armed) return true;
  const original = btn.textContent;
  btn.dataset.armed = "1";
  btn.textContent = prompt;
  setTimeout(() => { delete btn.dataset.armed; btn.textContent = original; }, 4000);
  return false;
}

function selectModel(model, btn = null) {
  if (model === currentModel) { els.dialog.close(); return; }
  const chatting = els.messages.querySelector(".msg.user");
  if (chatting && !confirmClick(btn, "Starts a new chat: click again")) return;
  currentModel = model;
  remember("model", model);
  warm(model);
  if (chatting) newChat();
  if (els.dialog.open) els.dialog.close();
  showModel();
  renderStatus();
  announce(`Now using ${nameOf(model)}.`);
}

// One row per catalog model (download / use), plus any other installed models.
function modelRows(container, { onlyFitting = false } = {}) {
  const sig = JSON.stringify([state.catalog, state.downloads, state.models, state.machine, state.disk_free_gb,
    currentModel, onlyFitting]);
  if (container.dataset.sig === sig) return;  // unchanged: keep the buttons a click or keyboard focus is on
  container.dataset.sig = sig;
  const focusedKey = document.activeElement?.closest?.(".model-row")?.dataset.key;
  container.innerHTML = "";
  const rows = state.catalog.filter((c) => !onlyFitting || (c.fits && c.fits_disk) || c.installed);
  for (const c of rows) {
    const current = c.installed && c.model === currentModel;
    const job = jobFor(`model:${c.model}`);
    const row = document.createElement("div");
    row.className = "model-row" + (current ? " current" : "") + (c.fits ? "" : " unfit");
    row.dataset.key = c.key;
    const memory = c.fits ? `needs ${c.min_ram} GB of memory (RAM)`
      : `needs ${c.min_ram} GB of memory (RAM); this computer has ${state.machine.ram_gb} GB`;
    row.innerHTML = `<div class="mr-main">
        <div class="mr-title">${esc(c.name)} <span class="mr-maker">by ${esc(c.maker)}</span>
          ${c.recommended ? '<span class="badge">Recommended for this computer</span>' : ""}
          ${current ? '<span class="badge inuse">In use</span>' : ""}</div>
        <div class="mr-blurb">${esc(c.blurb)}</div>
        <div class="mr-meta">${c.installed ? "Downloaded" : `${c.gb} GB download`} · ${memory}</div>
      </div><div class="mr-action"></div>`;
    const action = row.querySelector(".mr-action");
    const button = (label, cls, onclick, disabled = false) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = cls; b.textContent = label; b.disabled = disabled; b.onclick = onclick;
      b.setAttribute("aria-label", `${label}: ${c.name}`);
      action.appendChild(b);
    };
    if (c.installed) {
      button(current ? "In use" : "Use this", current ? "ghost" : "primary", (e) => selectModel(c.model, e.currentTarget), current);
    } else if (job && ["starting", "downloading"].includes(job.status)) {
      const pct = job.total ? Math.round((job.completed / job.total) * 100) : 0;
      action.innerHTML = `<progress max="100" value="${pct}" aria-label="Downloading ${esc(c.name)}"></progress>
        <p class="meta">${job.total ? `${(job.completed / 1e9).toFixed(1)} of ${(job.total / 1e9).toFixed(1)} GB` : "Starting…"}</p>`;
    } else if (!state.ollama) {
      action.innerHTML = `<p class="meta">Start the AI engine first</p>`;
    } else if (!c.fits_disk) {
      action.innerHTML = `<p class="meta">Needs ${c.gb + 5} GB free disk; ${state.disk_free_gb} GB free</p>`;
    } else if (c.fits || onlyFitting) {
      if (job?.status === "error") action.insertAdjacentHTML("beforeend", `<p class="meta error">${esc(job.error)}</p>`);
      button(job?.status === "error" ? "Try again" : `Download ${c.gb} GB`, c.recommended ? "primary" : "ghost",
        () => startModelDownload(c));
    } else {
      action.innerHTML = `<p class="meta">Too big for this computer</p>`;
    }
    container.appendChild(row);
  }
  const others = state.models.filter((m) => !state.catalog.some((c) => c.installed && c.model === m.model));
  if (others.length && !onlyFitting) {
    container.insertAdjacentHTML("beforeend", `<div class="group-title">Other models on this computer</div>`);
    for (const m of others) {
      const current = m.model === currentModel;
      const row = document.createElement("div");
      row.className = "model-row" + (current ? " current" : "");
      row.dataset.key = m.model;
      row.innerHTML = `<div class="mr-main"><div class="mr-title">${esc(m.name)}
        ${current ? '<span class="badge inuse">In use</span>' : ""}</div>
        <div class="mr-meta">${m.tested ? "Another copy of a model listed above." : "Not tested with this assistant; answers may be worse."}</div></div>
        <div class="mr-action"><button type="button" class="ghost" ${current ? "disabled" : ""}>${current ? "In use" : "Use this"}</button></div>`;
      row.querySelector("button").onclick = (e) => selectModel(m.model, e.currentTarget);
      container.appendChild(row);
    }
  }
  if (focusedKey) container.querySelector(`.model-row[data-key="${CSS.escape(focusedKey)}"] button`)?.focus();
}

function renderModels() {
  const engine = state.engine?.running;
  els.modelsIntro.textContent = `This ${state.machine.os} computer has ${state.machine.ram_gb} GB of memory (RAM) and `
    + `${state.disk_free_gb} GB of free disk space. Bigger models know more but need more memory and are slower. `
    + "Download while you have internet, and leave the assistant open until it finishes; an interrupted download picks up where it left off."
    + (engine ? ` AI engine: Ollama ${engine.version}, ${engine.ours ? "built into the assistant" : "the Ollama app running on this computer"}.` : "");
  modelRows(els.modelsList);
}
function openModels() {
  if (!state) return;
  renderModels();
  els.dialog.showModal();
}

async function startModelDownload(c) {
  try {
    const resp = await api("/api/pull", { method: "POST", body: JSON.stringify({ model: c.model }) });
    if (resp.status === 409) announce(`${c.name} is already downloading.`);
  } catch { /* status polling shows any problem */ }
  loadStatus();
}

async function startLibraryDownload(pack) {
  try {
    const resp = await api("/api/library", { method: "POST", body: JSON.stringify({ pack }) });
    if (!resp.ok) announce((await resp.json().catch(() => ({}))).error || "Couldn't start the library download.");
  } catch (err) {
    if (!(err instanceof StaleTab)) announce("Couldn't start the library download.");
  }
  loadStatus();
}
$("library-update-btn").onclick = () => {
  const update = state?.update?.library;
  if (!update) return;
  openLibrary();
  startLibraryDownload(update.id);
};

// Someone with an AI but no library: the app works, from the AI's memory; say why, and how to get the library.
function renderLibraryMissing(setupShown) {
  const s = state, note = $("library-missing");
  const missing = !setupShown && s.models.length && !s.library;
  note.hidden = !missing;
  if (!missing) return;
  const html = s.library_away
    ? `The library isn't where it was: <code>${esc(s.library_dir)}</code>. If it's on a drive, plug the drive in.
       <button class="link" type="button" id="missing-library">Library window</button>`
    : `No D&amp;D rules library is installed yet.
       <button class="link" type="button" id="missing-library">Install a library</button>
       or add permitted references under Your files to check rules answers.`;
  if (note.dataset.sig === html) return;
  note.dataset.sig = html;
  note.innerHTML = html;
  $("missing-library").onclick = () => openLibrary();
}

// ---------- first-run setup: choose a library and an AI, then one download that finishes on its own ----------
const TYPICAL_SPEED = 50e6 / 8;  // bytes a second on typical home internet (50 Mb/s), for estimates before it starts
const busyJob = (job) => job && ["starting", "downloading", "unpacking"].includes(job.status);
const bare = (model) => (model || "").replace(/:latest$/, "");
const hasModel = (model) => !!model && state.models.some((m) => bare(m.model) === bare(model));
const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const gbText = (bytes) => `${(bytes / 1e9).toFixed(1)} GB`;
const speedText = (bytesPerSecond) => {  // in megabits a second (Mb/s), like internet plans
  const mbits = (bytesPerSecond * 8) / 1e6;
  return `${mbits >= 10 ? Math.round(mbits) : mbits.toFixed(1)} Mb/s`;
};
let doneJobs = new Set(), setupSig = "", sawSetup = false;
let armedKey = "", armedUntil = 0;  // a button waiting for its second click, kept while the screen redraws
const isArmed = (key) => armedKey === key && Date.now() < armedUntil;
function arm(key, redraw) {
  armedKey = key;
  armedUntil = Date.now() + 5000;
  redraw();
  setTimeout(redraw, 5100);  // back to its own label
}
let packNames = {};                         // pack id -> what the setup screen showed for it
let choice = { pack: null, model: null };   // what is picked on the setup screen
let needs = { library: false, ai: false };  // what the setup screen offers to download
let moreModels = false;                     // "Other AI models" is open

function progressHTML(job, doing, label) {  // setup and reference-library downloads
  const pct = job.total ? Math.round((job.completed / job.total) * 100) : 0;
  return `<p>${job.status === "unpacking" ? "Unpacking… (a few minutes)" : doing}</p>
    <progress max="100" value="${pct}" aria-label="${label}"></progress>
    <p class="meta">${job.total ? `${(job.completed / 1e9).toFixed(1)} of ${(job.total / 1e9).toFixed(1)} GB · ` : ""}Leave the assistant open until it finishes. If it gets interrupted, start it again and it picks up where it left off.</p>`;
}
function sizeText(gb) {
  if (gb < 0.001) return `${Math.ceil(gb * 1e6)} KB`;
  if (gb < 0.1) return `${(gb * 1000).toFixed(1)} MB`;
  return `${gb >= 10 ? Math.round(gb) : (+gb).toFixed(1)} GB`;
}
function timeText(seconds) {
  let minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 2) return "about a minute";
  if (minutes < 60) return `about ${minutes} minutes`;
  let hours = Math.floor(minutes / 60);
  minutes = Math.round((minutes % 60) / 10) * 10;
  if (minutes === 60) { hours += 1; minutes = 0; }
  const h = `${hours} hour${hours > 1 ? "s" : ""}`;
  return hours >= 3 || !minutes ? `about ${h}` : `about ${h} ${minutes} minutes`;
}
function option(name, value, checked, enabled, body) {
  return `<label class="ob-option${checked ? " on" : ""}${enabled ? "" : " unfit"}">
    <input type="radio" name="ob-${name}" value="${esc(value)}"${checked ? " checked" : ""}${enabled ? "" : " disabled"}>
    <span class="ob-main">${body}</span></label>`;
}
function part(num, title, why, body, done = false) {
  return `<section class="ob-part${done ? " done" : ""}"><h3><span class="num">${done ? "✓" : num}</span>${title}</h3>
    ${why ? `<p class="ob-why">${why}</p>` : ""}${body}</section>`;
}

// The AI models to offer: the ones that fit this computer, the best one first. If none fits, the smallest, as slow.
function setupModels(s) {
  const rows = s.catalog.map((c) => ({ ...c, pickable: c.installed || (c.fits && c.fits_disk) }));
  if (rows.length && !rows.some((r) => r.pickable)) {
    const small = rows.reduce((a, b) => (b.gb < a.gb ? b : a));
    if (small.fits_disk) Object.assign(small, { pickable: true, slow: true });
  }
  return rows;
}

function chooseView(s) {
  const packs = s.packs || [], models = setupModels(s);
  const aiUnknown = !s.ollama && s.ollama_installed;  // its engine is starting: which models it has isn't known yet
  needs = { library: !s.library, ai: !aiUnknown && !s.models.length };
  if (needs.library && !packs.some((p) => p.id === choice.pack)) choice.pack = (packs.find((p) => p.id === "lite") || packs[0])?.id || null;
  if (needs.ai && !models.some((m) => m.model === choice.model && m.pickable)) {
    choice.model = (models.find((m) => m.recommended && m.pickable) || models.find((m) => m.pickable))?.model || null;
  }
  const pack = needs.library ? packs.find((p) => p.id === choice.pack) : null;
  const model = needs.ai ? models.find((m) => m.model === choice.model && m.pickable) : null;
  const engineGB = needs.ai && !s.ollama_installed && s.engine?.downloadable ? s.engine.gb : 0;
  const modelGB = model && !model.installed ? model.gb : 0;
  const downloadGB = (pack?.gb || 0) + modelGB + engineGB;
  const diskGB = Math.ceil((pack?.disk_gb || 0) + modelGB + engineGB * 2.5 + 5);  // 5: room to spare afterwards

  let lib;
  if (!needs.library) lib = `<p class="ob-done">Already on this computer: ${s.library.articles.toLocaleString()} articles.</p>`;
  else if (packs.length) {
    lib = packs.map((p) => {
      const fits = p.disk_gb + 5 <= s.disk_free_gb;
      return option("pack", p.id, p.id === choice.pack, fits, `<span class="ob-name">${esc(p.name)}</span>
        <span class="ob-size">${sizeText(p.gb)}</span>
        <span class="ob-about">${esc(p.about)}.${p.articles ? ` ${p.articles.toLocaleString()} articles.` : ""}</span>
        <span class="ob-meta">${fits ? `${cap(timeText((p.gb * 1e9) / TYPICAL_SPEED))} to download · needs ${p.disk_gb} GB free while it installs`
          : `Needs ${p.disk_gb + 5} GB of free disk space; this computer has ${s.disk_free_gb} GB`}</span>`);
    }).join("");
  } else {
    lib = s.packs_error === "unavailable"
      ? `<p>A downloadable D&amp;D rules library is not available yet. You can import permitted reference files after setup.</p>`
      : s.packs_error === "offline"
      ? `<p>Connect to the internet to download the library; this page notices on its own when you're online. If you have a
        library folder already (from a USB stick, say), choose it with Keep it somewhere else below.</p>`
      : `<p class="meta">Getting the list of libraries…</p>`;
  }

  let ai;
  if (aiUnknown) {
    ai = s.ollama_starting ? `<p class="meta">Getting the AI engine ready… (a few seconds)</p>`
      : `<p>The AI engine didn't start. <button class="ghost" type="button" id="start-ollama">Start it again</button></p>`;
  } else if (!needs.ai) {
    ai = `<p class="ob-done">Already on this computer: ${esc(nameOf(currentModel || s.models[0].model))}. You can change it any time with Model at the top.</p>`;
  } else {
    const modelOption = (m) => {
      const why = m.slow ? `Needs ${m.min_ram} GB of memory and this computer has ${s.machine.ram_gb} GB, so answers will be slow`
        : !m.fits ? `Needs ${m.min_ram} GB of memory (RAM); this computer has ${s.machine.ram_gb} GB`
        : !m.fits_disk && !m.installed ? `Needs ${m.gb + 5} GB of free disk space; this computer has ${s.disk_free_gb} GB`
        : m.installed ? "Already on this computer" : `${cap(timeText((m.gb * 1e9) / TYPICAL_SPEED))} to download`
          + (m.preview_cached ? " (seconds in this preview: it's on this Mac)" : "");
      return option("model", m.model, m.model === choice.model && m.pickable, m.pickable, `<span class="ob-name">${esc(m.name)}</span>
        <span class="ob-size">${m.installed ? "" : sizeText(m.gb)}</span>${m.recommended ? ' <span class="badge">Best for this computer</span>' : ""}
        <span class="ob-about">${esc(m.blurb)}</span>
        <span class="ob-meta">${why} · by ${esc(m.maker)}</span>`);
    };
    // The best one for this computer, and the rest folded away (the ones that fit first), so the choice is easy.
    const best = models.find((m) => m.recommended && m.pickable) || models.find((m) => m.pickable);
    const others = [...models.filter((m) => m !== best && m.pickable), ...models.filter((m) => !m.pickable)];
    const open = moreModels || (best && choice.model !== best.model);
    ai = (best ? modelOption(best) : `<p class="error">None of the AI models fits on this computer
        (${s.machine.ram_gb} GB of memory, ${s.disk_free_gb} GB of free disk space). You can still download the library and
        search it yourself.</p>`)
      + (others.length ? `<details class="ob-more" id="ob-more"${open ? " open" : ""}><summary>${best ? "Other AI models" : "The AI models"}
          (${others.length})</summary>${others.map(modelOption).join("")}</details>` : "");
    if (!s.ollama_installed && !s.engine?.downloadable) {
      ai = `<p>The assistant uses the free Ollama app to run the AI on this computer. Install it while you have internet:
        <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>. Setup carries on by
        itself once Ollama is running.</p>` + ai;
    } else if (engineGB) {
      ai += `<p class="meta">Includes the AI engine that runs it on this computer (${sizeText(engineGB)}).</p>`;
    }
  }

  const waitEngine = aiUnknown && s.ollama_starting;
  const tooBig = downloadGB > 0 && diskGB > s.disk_free_gb;
  const ready = downloadGB > 0 && !tooBig && !waitEngine;  // either half alone, when the other can't be had
  const label = waitEngine ? "Getting ready…" : downloadGB ? `Download ${sizeText(downloadGB)}` : "Download";
  const note = tooBig
    ? `<p class="error">That needs about ${diskGB} GB of free disk space while it installs, and this computer has
        ${s.disk_free_gb} GB. Pick ${needs.library && pack?.id !== "lite" ? "Essentials or " : ""}a smaller AI, or free up some space.</p>`
    : downloadGB ? `<p class="meta"><strong>${cap(timeText((downloadGB * 1e9) / TYPICAL_SPEED))}</strong> on typical home
        internet (50 Mb/s). It keeps going if the internet drops or the computer sleeps.</p>` : "";
  if (needs.library) {
    lib += `<p class="ob-where meta">It will be kept in <code>${esc(s.library_dir)}</code>.
      <button class="link" type="button" id="ob-where">Keep it somewhere else</button></p>`;
  }
  return `<div class="ob-hero"><h1>Set up the D&amp;D 2024 Rules Assistant</h1>
      <p>This setup prepares the local AI; it does not include the complete official rulebooks. For rules answers, use
        the available SRD library or import references you are entitled to use, and
        check cited passages. The 2024 rules are revised fifth-edition rules, distinct from the 2014 rules; verify your
        sources match the edition you intend. Online searches require a provider key and pause for your approval.</p></div>
    ${part(1, "Local reference library", needs.library ? "The SRD is a limited reference, not the complete rulebooks." : "", lib, !needs.library)}
    ${part(2, "The AI", needs.ai ? "Runs on this computer and writes the answers. Bigger ones know more and make fewer mistakes." : "",
      ai, !needs.ai && !aiUnknown)}
    ${downloadGB || waitEngine ? `<div class="ob-go"><button class="primary big" type="button" id="ob-start"${ready ? "" : " disabled"}>${label}</button>${note}</div>` : ""}`;
}

// The setup's downloads, in order, with how far along each is.
function setupSteps(s) {
  const st = s.setup, steps = [];
  if (st.pack) {
    steps.push({ kind: "library", name: `Library: ${esc(packNames[st.pack]?.name || st.pack)}`, gb: packNames[st.pack]?.gb || 0,
      done: !!s.library && (!s.library.pack || s.library.pack === st.pack), job: jobFor(`library:${st.pack}`) });
  }
  if (st.model) {
    const engine = jobFor("engine");
    if (engine || (!s.ollama_installed && s.engine?.downloadable)) {
      steps.push({ kind: "engine", name: "AI engine", gb: s.engine?.gb || 0, done: s.ollama_installed, job: engine });
    }
    const entry = s.catalog.find((c) => bare(c.model) === bare(st.model));
    steps.push({ kind: "model", name: `AI: ${esc(entry?.name || nameOf(st.model))}`, gb: entry?.gb || 0,
      done: hasModel(st.model), job: jobFor(`model:${st.model}`), cached: !!entry?.preview_cached });
  }
  let total = 0, done = 0, rate = 0, waiting = 0;  // waiting: bytes still to download, for the time left
  for (const step of steps) {
    step.bytes = step.job?.total || step.gb * 1e9;
    total += step.bytes;
    if (step.done) { done += step.bytes; continue; }
    const have = busyJob(step.job) ? step.job.completed : 0;
    if (busyJob(step.job)) { done += have; rate = step.job.rate || 0; step.active = true; }
    step.left = step.bytes - have;
    if (!step.cached) waiting += step.left;
  }
  return { steps, total, done, rate, waiting, pct: total ? Math.min(100, Math.floor((done / total) * 100)) : 0 };
}

function stepLine(s, step, first, rate) {
  const st = s.setup, job = step.job, here = st.step === step.kind || (st.step === "wait" && step.kind === "model");
  let icon = "", text;
  if (step.done) {
    icon = "✓";
    text = step.kind === "library" && s.library
      ? `Ready: ${s.library.articles.toLocaleString()} articles. <button class="link" type="button" id="ob-search">Search it now</button>`
      : "Ready.";
  } else if (job?.status === "unpacking") {
    text = "Unpacking… (a few minutes)";
  } else if (busyJob(job)) {
    text = job.total ? `${gbText(job.completed)} of ${gbText(job.total)}${rate > 0 && !step.cached ? ` · ${timeText(step.left / rate)} left` : ""}`
      : "Starting…";
  } else if (here && st.waiting === "retry") {
    text = `${esc(st.error || "The download stopped.")} Trying again in ${st.retry_in} s.
      <button class="link" type="button" id="ob-retry">Try now</button>`;
  } else if (here && st.waiting === "stuck") {
    text = `<span class="error">${esc(st.error || "The download stopped.")}</span>
      <button class="ghost" type="button" id="ob-retry">Try again</button>`;
  } else if (step.kind === "model" && st.waiting === "engine-starting") {
    text = "Starting the AI engine…";
  } else if (step.kind === "model" && st.waiting === "install-engine") {
    text = `Install the free Ollama app to run it: <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>.
      Setup carries on by itself once Ollama is running.`;
  } else {
    text = `<span class="meta">${first ? "Starting…" : rate > 0 && !step.cached ? `Next: ${gbText(step.left)}, ${timeText(step.left / rate)}` : "Next"}</span>`;
  }
  if (step.cached && !step.done) text += ` <span class="meta">(on this Mac already, so in this preview it takes seconds)</span>`;
  const cls = step.done ? "done" : busyJob(job) ? "active" : here && st.waiting ? "problem" : "";
  return `<li class="${cls}"><span class="ob-icon" aria-hidden="true">${icon}</span><span><strong>${step.name}</strong> · ${text}</span></li>`;
}

function progressView(s) {
  const p = setupSteps(s);
  const left = p.rate > 0 && p.waiting > 0 ? ` · ${timeText(p.waiting / p.rate)} left in all` : "";
  const speed = p.rate > 0 ? ` · <span title="Download speed in megabits a second, the unit internet plans use">${speedText(p.rate)}</span>` : "";
  const library = p.steps.find((x) => x.kind === "library");
  const firstOpen = p.steps.find((x) => !x.done);
  const tip = library?.done && p.steps.some((x) => x.kind === "model" && !x.done)
    ? `<p class="ob-tip">The library is ready, so you can already search it yourself while the AI downloads.</p>` : "";
  return `<div class="ob-hero"><h1>Setting up the D&amp;D 2024 Rules Assistant</h1></div>
    <section class="ob-part">
      <progress max="100" value="${p.pct}" aria-label="Setup download, ${p.pct}%"></progress>
      <p class="ob-total"><strong>${p.pct}%</strong> · ${gbText(p.done)} of ${gbText(p.total)}${speed}${left}</p>
      <ul class="ob-steps">${p.steps.map((x) => stepLine(s, x, x === firstOpen, p.rate)).join("")}</ul>
    </section>
    ${tip}
    <p class="meta ob-foot">Leave the assistant open, with the computer plugged in if you can. If the internet drops or the
      computer sleeps, it carries on by itself; if you quit, it picks up where it left off the next time you open it.
      <button class="link" type="button" id="ob-change">${isArmed("change") ? "Click again to stop the download and choose again" : "Change what to download"}</button></p>`;
}

function renderSetup() {
  const s = state;
  // A model that just finished downloading becomes the one in use if nothing is selected yet.
  for (const job of s.downloads.filter((d) => d.status === "done" && d.key.startsWith("model:"))) {
    if (doneJobs.has(job.key)) continue;
    doneJobs.add(job.key);
    const model = job.key.slice(6).replace(/:latest$/, "");
    if (!currentModel && s.models.some((m) => m.model === model)) selectModel(model);
  }
  for (const p of s.packs || []) packNames[p.id] = p;
  // The setup screen is for someone with no AI yet, or while setup runs. Not while the engine is only starting for
  // someone who has a library (an existing user, whose models aren't known yet); and someone with an AI but no
  // library (a download never finished, or the library is on a drive that's unplugged) gets the app with a note.
  const engineStarting = !s.ollama && s.ollama_installed;
  const show = !!s.setup || (!s.models.length && !(engineStarting && s.library));
  const firstRun = show && !s.models.length;  // nothing to chat with yet: no toolbar or question box
  const chatting = !!els.messages.querySelector(".msg");
  if (s.setup) sawSetup = true;
  document.body.classList.toggle("onboarding", firstRun);
  els.setup.hidden = !show;
  els.setup.classList.toggle("compact", show && chatting);
  els.welcome.hidden = show || chatting;
  renderLibraryMissing(show);
  const libraryNote = s.models.length && !s.library && chatting  // before a chat, the note at the top says it
    ? "No rules library is installed. Import permitted references to check rules answers." : "";
  if (libraryNote || els.composerNote.dataset.setup) {
    els.composerNote.textContent = libraryNote;
    els.composerNote.hidden = !libraryNote;
    if (libraryNote) els.composerNote.dataset.setup = "1"; else delete els.composerNote.dataset.setup;
  }
  if (!show) {
    if (sawSetup && isReady()) {  // a setup this page watched just finished
      $("ready-note").hidden = false;
      announce("AI setup is done. D&D rules coverage depends on the sources you add.");
      sawSetup = false;
    }
    setupSig = ""; els.setup.innerHTML = "";
    return;
  }
  const html = s.setup ? progressView(s) : chooseView(s);
  if (html === setupSig) return;  // rebuilding an unchanged screen would knock keyboard focus off its buttons
  setupSig = html;
  const focused = document.activeElement;
  const focusedId = focused?.id, focusedRadio = focused?.name?.startsWith("ob-") ? [focused.name, focused.value] : null;
  els.setup.innerHTML = html;
  for (const r of els.setup.querySelectorAll('input[name="ob-pack"]')) r.onchange = () => { choice.pack = r.value; renderSetup(); };
  for (const r of els.setup.querySelectorAll('input[name="ob-model"]')) r.onchange = () => { choice.model = r.value; renderSetup(); };
  if ($("ob-start")) $("ob-start").onclick = startSetup;
  if ($("ob-more")) $("ob-more").ontoggle = (e) => { moreModels = e.currentTarget.open; };
  if ($("ob-retry")) $("ob-retry").onclick = () => api("/api/setup/retry", { method: "POST", body: "{}" }).then(loadStatus);
  if ($("ob-change")) {
    $("ob-change").onclick = () => {
      if (isArmed("change")) { armedKey = ""; changeSetup(); } else arm("change", () => { setupSig = ""; renderSetup(); });
    };
  }
  if ($("ob-search")) $("ob-search").onclick = () => { showReader($("ob-search")); els.search.focus(); };
  if ($("start-ollama")) $("start-ollama").onclick = () => api("/api/start-ollama", { method: "POST", body: "{}" }).then(loadStatus);
  if ($("ob-where")) $("ob-where").onclick = () => moveLibrary();
  if (focusedId && $(focusedId)) $(focusedId).focus();
  else if (focusedRadio) els.setup.querySelector(`input[name="${focusedRadio[0]}"][value="${CSS.escape(focusedRadio[1])}"]`)?.focus();
}

async function startSetup(e) {
  e.currentTarget.disabled = true;
  const body = { pack: needs.library ? choice.pack : null, model: needs.ai ? choice.model : null };
  try {
    const resp = await api("/api/setup", { method: "POST", body: JSON.stringify(body) });
    if (!resp.ok) announce((await resp.json().catch(() => ({}))).error || "Couldn't start the download.");
    else announce("Downloading. This page shows how far along it is.");
  } catch { /* the status poll shows any problem */ }
  loadStatus();
}

async function changeSetup() {
  try { await api("/api/setup/cancel", { method: "POST", body: "{}" }); } catch { /* shown via status */ }
  setupSig = "";
  loadStatus();
}

// ---------- the Library window: which pack is installed, the other one, and where it's kept (#4, #9) ----------
const libraryDialog = $("library-dialog");
let librarySig = "", libraryNote = null;  // libraryNote: {text, error} about the last move
const packName = (id) => packNames[id]?.name || { lite: "Essentials", full: "Everything" }[id] || id;

function openLibrary(keepNote = false) {
  if (!state) return;
  if (keepNote !== true) libraryNote = null;
  librarySig = "";
  renderLibrary();
  if (!libraryDialog.open) libraryDialog.showModal();
}

function renderLibrary() {
  const s = state, lib = s.library, move = jobFor("library-move");
  const update = s.update?.library;
  const otherBusy = activeJobs().some((j) => j.key.startsWith("library:") || j.key === "library-move");
  let html = lib
    ? `<h3>${lib.pack ? `${esc(packName(lib.pack))} is installed` : "Your library"}</h3>
       <p>${lib.articles.toLocaleString()} articles from ${lib.sources} sources.</p>`
    : `<h3>No library yet</h3><p>Choose an available rules pack or import permitted references under Your files.</p>`;
  html += `<p class="meta">Kept in <code>${esc(s.library_dir)}</code></p>`;
  if (busyJob(move)) {
    html += progressHTML(move, "Moving the library to the new folder…", "Library move");
  } else {
    if (move?.status === "error") html += `<p class="error">${esc(move.error)}</p>`;
    if (libraryNote) html += `<p class="${libraryNote.error ? "error" : "meta"}">${esc(libraryNote.text)}</p>`;
    html += `<p class="lib-actions">${lib ? `<button class="ghost" type="button" id="lib-show">Show the folder</button> ` : ""}
      <button class="ghost" type="button" id="lib-move"${otherBusy ? " disabled" : ""}>${lib ? "Move it…" : "Keep it somewhere else…"}</button></p>
      <p class="meta">${lib ? "Move it to another folder or an external drive. If that folder already holds a library, the assistant uses that one instead." : "Pick where the library goes before you download it, an external drive for instance."}</p>`;
  }
  if (update) {
    const job = jobFor(`library:${update.id}`);
    html += `<h3>Library update available</h3>
      <p>${esc(update.label)}. Published ${esc(update.version)}. Your current library stays available until the update is ready.</p>`;
    if (busyJob(job)) {
      html += progressHTML(job, "Updating the library…", "Library update");
    } else {
      html += `${job?.status === "error" ? `<p class="error">${esc(job.error)}</p>` : ""}
        <p class="meta">${sizeText(update.gb)} download.</p>
        <button class="primary" type="button" data-library-update="${esc(update.id)}"${otherBusy ? " disabled" : ""}>
          Download library update</button>`;
    }
  }
  const others = (s.packs || []).filter((p) => p.id !== lib?.pack && p.id !== update?.id);
  for (const p of others) {
    const job = jobFor(`library:${p.id}`), fits = p.disk_gb + 5 <= s.disk_free_gb;
    html += `<h3>${lib ? "Switch to" : "Download"} ${esc(p.name)}</h3>
      <p>${esc(p.about)}.${p.articles ? ` ${p.articles.toLocaleString()} articles.` : ""}</p>`;
    if (busyJob(job)) {
      html += progressHTML(job, `Downloading ${esc(p.name)}`, `${p.name} download`);
    } else {
      html += `${job?.status === "error" ? `<p class="error">${esc(job.error)}</p>` : ""}
        <p class="meta">${sizeText(p.gb)} download, ${timeText((p.gb * 1e9) / TYPICAL_SPEED)} on typical home internet. Needs
          ${p.disk_gb} GB free while it installs; this computer has ${s.disk_free_gb} GB.${lib ? " Your current library keeps working until the new one is ready, then the new one replaces it." : ""}</p>
        <button class="${lib ? "ghost" : "primary"}" type="button" data-pack="${esc(p.id)}"${fits && !otherBusy ? "" : " disabled"}>
          ${isArmed(`switch:${p.id}`) ? "Click again to download it" : `${lib ? "Switch to" : "Download"} ${esc(p.name)} (${sizeText(p.gb)})`}</button>`;
    }
  }
  if (!(s.packs || []).length) {
    html += `<p class="meta">${s.packs_error === "offline" ? "Connect to the internet to see the libraries you can download."
      : s.packs_error === "unavailable" ? "The list of libraries isn't available right now. It checks again every minute."
      : "Getting the list of libraries…"}</p>`;
  }
  if (html === librarySig) return;  // rebuilding an unchanged window would knock keyboard focus off its buttons
  librarySig = html;
  const focusedId = document.activeElement?.id;
  $("library-body").innerHTML = html;
  if ($("lib-show")) $("lib-show").onclick = () => api("/api/library/open", { method: "POST", body: "{}" }).catch(() => {});
  if ($("lib-move")) $("lib-move").onclick = () => moveLibrary();
  for (const b of $("library-body").querySelectorAll("button[data-pack]")) {
    const key = `switch:${b.dataset.pack}`;
    b.onclick = () => {
      if (!state.library || isArmed(key)) { armedKey = ""; startLibraryDownload(b.dataset.pack); }
      else arm(key, () => { librarySig = ""; renderLibrary(); });
    };
  }
  for (const b of $("library-body").querySelectorAll("button[data-library-update]")) {
    b.onclick = () => startLibraryDownload(b.dataset.libraryUpdate);
  }
  if (focusedId && $(focusedId)) $(focusedId).focus();
}

function renderReaderLibrary() {
  const lib = state?.library, line = $("reader-lib");
  line.hidden = !lib;
  if (!lib) return;
  const html = `${lib.pack ? esc(packName(lib.pack)) : "Library"}: ${lib.articles.toLocaleString()} articles ·
    <button class="link" type="button" id="reader-manage">Switch or move the library</button>`;
  if (line.dataset.sig === html) return;
  line.dataset.sig = html;
  line.innerHTML = html;
  $("reader-manage").onclick = () => openLibrary();
}

// The system's folder dialog; in a browser (no app window), a plain text box instead.
async function chooseFolder(start, question) {
  try {
    const resp = await api("/api/pick-folder", { method: "POST", body: JSON.stringify({ start }) });
    if (resp.status === 501) return window.prompt(question, start || "")?.trim() || null;
    return resp.ok ? (await resp.json()).path : null;
  } catch { return null; }
}

async function moveLibrary() {
  const folder = await chooseFolder(state.library_dir, "Which folder should the library go in?");
  if (!folder) return;
  libraryNote = null;
  try {
    const resp = await api("/api/library/move", { method: "POST", body: JSON.stringify({ folder }) });
    const out = await resp.json().catch(() => ({}));
    if (!resp.ok) libraryNote = { text: out.error || "Couldn't move the library.", error: true };
    else if (out.existing) libraryNote = { text: "That folder already had a library, so the assistant uses it now." };
    else if (out.same) libraryNote = { text: "The library is already there." };
  } catch { return; }
  librarySig = setupSig = "";
  await loadStatus();
  if (libraryNote) { announce(libraryNote.text); if (!libraryDialog.open && libraryNote.error) openLibrary(true); }
}

$("close-library").onclick = () => libraryDialog.close();
$("library-install-btn").onclick = () => openLibrary();
libraryDialog.onclick = (e) => { if (e.target === libraryDialog) libraryDialog.close(); };
els.status.addEventListener("click", (e) => {
  if (e.target.id === "status-library") openLibrary();
  if (e.target.id === "status-start") api("/api/start-ollama", { method: "POST", body: "{}" }).then(loadStatus).catch(() => {});
});

// ---------- chat ----------
function addMessage(role, html) {
  const div = document.createElement("div");
  div.className = "msg " + role;
  div.innerHTML = html;
  els.messages.appendChild(div);
  return div;
}
function scrollDown() {
  const m = els.messages;
  if (m.scrollHeight - m.scrollTop - m.clientHeight < 160) m.scrollTop = m.scrollHeight;
}
function setBusy(controller) {
  busy = controller;
  els.send.textContent = controller ? "Stop" : "Send";
  els.send.classList.toggle("stop", !!controller);
  els.send.setAttribute("aria-label", controller ? "Stop the answer" : "Send question");
}
const webApprovalDialog = $("web-approval-dialog");
async function requestWebApproval(ev, signal) {
  if (!ev.id || typeof ev.query !== "string" || typeof ev.provider !== "string") {
    throw new Error("The server sent an incomplete online-search approval request.");
  }
  const query = $("web-approval-query"), provider = $("web-approval-provider");
  const error = $("web-approval-error"), status = $("web-approval-status");
  const approve = $("web-approval-approve"), cancel = $("web-approval-cancel");
  query.value = ev.query;
  provider.textContent = ev.provider;
  error.hidden = true;
  error.textContent = "";
  status.textContent = "Waiting for your decision.";
  if (!webApprovalDialog.open) webApprovalDialog.showModal();
  query.focus();
  return new Promise((resolve) => {
    let submitting = false;
    const finish = (approved) => {
      if (submitting) return;
      submitting = true;
      approve.disabled = cancel.disabled = true;
      query.disabled = true;
      error.hidden = true;
      status.textContent = "Sending your decision…";
      api("/api/web-search/approve", {
        method: "POST",
        body: JSON.stringify({ id: ev.id, approved, query: query.value }),
      }).then(async (resp) => {
        const result = await resp.json().catch(() => ({}));
        if (!resp.ok || result.error || result.ok === false) {
          throw new Error(result.error || `Approval request failed (${resp.status}).`);
        }
        signal?.removeEventListener("abort", onAbort);
        webApprovalDialog.removeEventListener("cancel", onDialogCancel);
        webApprovalDialog.close();
        resolve(approved);
      }).catch((err) => {
        error.textContent = err instanceof StaleTab
          ? "The assistant was restarted. Reload the page before responding to this request."
          : err.message || "Couldn't send your decision. Try again.";
        error.hidden = false;
        status.textContent = "";
        submitting = false;
        query.disabled = false;
        approve.disabled = cancel.disabled = false;
      });
    };
    const onAbort = () => finish(false);
    const onDialogCancel = (event) => {
      event.preventDefault();
      finish(false);
    };
    approve.onclick = () => finish(true);
    cancel.onclick = () => finish(false);
    webApprovalDialog.addEventListener("cancel", onDialogCancel);
    signal?.addEventListener("abort", onAbort, { once: true });
    if (signal?.aborted) onAbort();
  });
}
function newChat() {
  if (busy) busy.abort();
  conversation = null;
  lastCampaignAnswer = null;
  for (const m of [...els.messages.querySelectorAll(".msg")]) m.remove();
  els.welcome.hidden = false;
  if (!els.reader.hidden) hideReader();  // the article belonged to the old chat
}

function sourceButton(source, how, strong) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "chip" + (strong ? " read" : "");
  b.innerHTML = `${esc(source.title)} <span class="src">· ${esc(source.source)}</span>${source.official ? ' <span class="official" title="Official source; verify its edition and context.">Official</span>' : ""}`;
  b.onclick = () => openArticle(source.id, how, b);
  return b;
}

function needModel(text) {  // keep the question in the box so it can be sent once a model is ready
  els.input.value = text;
  autosize();
  els.composerNote.textContent = "Download an AI first (in the setup above). Your question will wait here.";
  els.composerNote.hidden = false;
  announce(els.composerNote.textContent);
  els.setup.scrollIntoView({ behavior: "smooth" });
}

async function ask(text) {
  text = text.trim();
  if (busy || !text) return;
  if (!currentModel) { await loadStatus(); if (!currentModel) { needModel(text); return; } }
  els.composerNote.hidden = true;
  const model = currentModel;
  const chatScope = { ...campaignScope };
  lastCampaignAnswer = null;
  const firstLoad = !isLoaded(model);
  els.welcome.hidden = true;
  addMessage("user", `<div class="bubble">${esc(text)}</div>`);
  const msg = addMessage("assistant", `<details class="how" open><summary>Working on it…</summary><div class="activity"></div></details>
    <div class="answer cursor"></div><div class="remembered"></div>
    <div class="answer-foot"><div class="meta"></div><button type="button" class="link reasoning-btn" aria-expanded="false">Show reasoning</button></div>
    <div class="reasoning" hidden><div class="reasoning-head"></div><div class="reasoning-note"></div><div class="reasoning-body"></div></div>
    <div class="sources"></div>`);
  const how = msg.querySelector(".how"), summary = how.querySelector("summary"), activity = how.querySelector(".activity");
  const answerEl = msg.querySelector(".answer"), meta = msg.querySelector(".meta"), sourcesEl = msg.querySelector(".sources");
  const started = Date.now();
  let answer = "", queued = false, steps = 0, failed = false, answered = false, stopped = false, unfinished = false;
  let thought = null, thoughts = 0, thoughtMs = 0, thinkSetting;  // thought: the stretch of reasoning streaming in now
  const remembered = msg.querySelector(".remembered"), changes = [];  // memory changes, announced together at the end
  const tick = setInterval(() => {
    summary.textContent = `${nameOf(model)} is working on it… ${Math.round((Date.now() - started) / 1000)} s`;
  }, 1000);
  const render = () => { queued = false; answerEl.innerHTML = md(answer); scrollDown(); };
  const note = (label, id, howText) => {
    const el = document.createElement(id ? "button" : "div");
    el.textContent = label;
    if (id) { el.type = "button"; el.className = "linklike"; el.onclick = () => openArticle(id, howText, el); }
    activity.appendChild(el);
    steps += 1;
    scrollDown();
  };
  // Its reasoning, hidden until the person presses Show reasoning: a timeline of each stretch of thinking and the
  // lookups in between, in the order they happened. It streams in while hidden, so it can be opened at any point.
  const reasonBtn = msg.querySelector(".reasoning-btn"), reasoning = msg.querySelector(".reasoning");
  const reasonHead = reasoning.querySelector(".reasoning-head"), reasonBody = reasoning.querySelector(".reasoning-body");
  const duration = (ms) => `${Math.max(1, Math.round(ms / 1000))} s`;
  const reasonStatus = (final) => {
    const who = nameOf(model);  // one title while it works (switching with each thought read as jumpy)
    // An unfinished answer (it never wrote one) gets no "before it answered".
    const until = answered && !unfinished ? " before it answered" : stopped ? " before you stopped it" : answered ? "" : " so far";
    reasonHead.textContent = !final ? (thoughts ? `${who}'s reasoning so far` : "No reasoning yet.")
      : thoughts ? `${who}'s reasoning${until} · ${duration(thoughtMs)} of thinking`
      : thinkSetting === false ? `${who} answered without reasoning first, because Reasoning is set to Off. Set it to Short or more before you ask, and it thinks first.`
      : thinkSetting === null ? `${who} doesn't reason before it answers, so there's nothing to show.`
      : "No reasoning to show for this answer.";
    reasoning.querySelector(".reasoning-note").textContent = thoughts
      ? "Before it answers, the AI thinks by writing notes to itself, and looks things up in between. In its notes, “the user” "
        + "means you. They can include ideas it dropped along the way, so go by the answer." : "";
    reasonHead.classList.toggle("plain", !thoughts);  // a sentence saying why there is none, not a heading
    reasonBody.hidden = !thoughts;
  };
  const row = (kind, cls) => {  // one entry in the timeline: what kind of step, then what it was; returns the second
    const el = document.createElement("div");
    el.className = `r-row ${cls}`;
    el.innerHTML = `<div class="r-kind"></div><div class="r-what"></div>`;
    el.firstChild.textContent = kind;
    reasonBody.appendChild(el);
    return el.lastChild;
  };
  reasonBtn.onclick = () => {
    reasoning.hidden = !reasoning.hidden;
    reasonBtn.textContent = reasoning.hidden ? "Show reasoning" : "Hide reasoning";
    reasonBtn.setAttribute("aria-expanded", String(!reasoning.hidden));
  };
  const paintThought = (t) => {
    t.queued = false;
    t.el.innerHTML = md(t.text.trim());  // models write their reasoning in Markdown too
    if (!reasoning.hidden) scrollDown();
  };
  const think = (text) => {
    if (!thought) {
      if (!text.trim()) return;  // blank lines before it starts
      thought = { el: row("Thought", "r-thought"), text: "", started: Date.now(), queued: false };
      thoughts += 1;
      reasonStatus(false);
    }
    thought.text += text;
    if (!thought.queued) { thought.queued = true; const t = thought; requestAnimationFrame(() => paintThought(t)); }
  };
  const endThought = () => {
    if (!thought) return;
    thoughtMs += Date.now() - thought.started;
    paintThought(thought);
    thought = null;
    reasonStatus(false);
  };
  const reasonStep = (ev) => {  // a lookup between its thoughts; an article it read opens on a click, as above
    const what = row({ search: "Searched", web_search: "Searched online", read: "Read", show: "Opened" }[ev.type], "r-step");
    if (ev.type === "search") { what.textContent = `the library for “${ev.query}”`; return; }
    if (ev.type === "web_search") {
      what.textContent = `for “${ev.query}”${ev.error ? ` · ${ev.error}` : ""}`;
      return;
    }
    const b = document.createElement("button");
    b.type = "button";
    b.className = "linklike";
    b.textContent = `${ev.title} · ${ev.source}`;
    b.onclick = () => openArticle(ev.id, ev.type === "read" ? "The answer used this part" : "The answer pointed here", b);
    what.appendChild(b);
  };
  const lookupLabel = (ev) => (ev.type === "search" ? `Searched the library: “${ev.query}”`
    : ev.type === "web_search" ? `Searched online: “${ev.query}”${ev.error ? ` · ${ev.error}` : ""}`
    : ev.type === "read" ? `Read: ${ev.title} · ${ev.source}` : `Opened for you: ${ev.title}`);
  reasonStatus(false);
  if (firstLoad) note("Loading the AI into memory. The first answer can take a minute, and the fans may spin up; that's normal.");
  setBusy(new AbortController());
  scrollDown();
  try {
    if (!conversation) {
      conversation = (await (await api("/api/new", { method: "POST", body: "{}" })).json()).conversation;
    }
    const resp = await api("/api/chat", {
      method: "POST", signal: busy.signal,
      body: JSON.stringify({ conversation, model, message: text, reasoning: els.reasoning.value, length: els.length.value,
        ...chatScope }),
    });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).error || `error ${resp.status}`);
    for await (const ev of events(resp)) {
      if (ev.type !== "thinking") endThought();
      if (["search", "web_search", "read", "show", "retry"].includes(ev.type)) {
        if (answer) { answer = ""; render(); }  // text before a lookup, or before it was asked again, is not the answer
        if (ev.type !== "retry") reasonStep(ev);
      }
      if (ev.type === "thinking") think(ev.text);
      else if (ev.type === "think_limit") {  // its reasoning reached the Reasoning limit; told to answer from what it had
        const said = `Its thinking reached the limit (${Number(ev.limit).toLocaleString()} tokens), so it answered from what it had.`;
        note(said);
        row("Limit", "r-step").textContent = said;
      } else if (ev.type === "retry") {
        note(ev.why === "search" ? "It answered from memory, so it was asked to search the library, as you asked."
          : ev.why === "web_search" ? "It answered from memory, so it was asked to search online, as you asked."
          : "It hadn't written an answer, so it was given the best articles it found and asked again.");
      } else if (ev.type === "memory_check") memoryChecking(msg, true);
      else if (ev.type === "memory") changes.push(showRemembered(remembered, ev));
      else if (ev.type === "memory_failed") memoryNote(remembered, "Couldn't update memory this time.");
      else if (ev.type === "memory_unchanged") memoryNote(remembered, "Memory didn't change. You can edit it yourself:", true);
      else if (ev.type === "campaign_note_check") memoryChecking(msg, true, "Saving campaign note…");
      else if (ev.type === "campaign_note_saved") {
        memoryChecking(msg, false);
        memoryNote(remembered, `Saved campaign note: ${ev.title}.`);
        announce(`Saved campaign note: ${ev.title}.`);
      } else if (ev.type === "campaign_note_unchanged") {
        memoryChecking(msg, false);
        memoryNote(remembered, "No campaign note saved. Specify what you want to add to the campaign notes.");
      } else if (ev.type === "campaign_note_failed") {
        memoryChecking(msg, false);
        memoryNote(remembered, "Couldn't save the campaign note. Try again or add it in Campaigns.");
      } else if (ev.type === "campaign_note_incomplete") {
        memoryNote(remembered, "No campaign note was saved because the answer didn't finish.");
      }
      else if (ev.type === "web_approval") {
        const approved = await requestWebApproval(ev, busy.signal);
        note(approved ? `Approved online search to ${ev.provider}: “${$("web-approval-query").value}”`
          : `Canceled online search to ${ev.provider}.`);
      }
      else if (ev.type === "search" || ev.type === "web_search") note(lookupLabel(ev));
      else if (ev.type === "read") note(lookupLabel(ev), ev.id, "The answer used this part");
      else if (ev.type === "show") {
        note(lookupLabel(ev), ev.id, "The answer pointed here");
        if (!narrow()) openArticle(ev.id, "The answer pointed here");
      } else if (ev.type === "token") {
        answer += ev.text;
        if (!queued) { queued = true; requestAnimationFrame(render); }
      } else if (ev.type === "error" && answered) {
        memoryNote(remembered, chatScope.campaign_id ? "Couldn't save the campaign note this time."
          : "Couldn't update memory this time.");  // the answer itself is fine
      } else if (ev.type === "error") {
        failed = true;
        meta.textContent = ev.message;
        meta.classList.add("error");
      } else if (ev.type === "done") {
        answered = true;  // a memory step may still follow
        unfinished = !!ev.unfinished;
        thinkSetting = ev.think;  // whether it was asked to reason first, for when it didn't
        reasonStatus(true);  // its reasoning for the answer is complete (the memory step's isn't shown)
        answer = ev.unfinished ? ev.answer || "" : ev.answer || answer;  // unfinished: what streamed isn't an answer
        if (chatScope.campaign_id && !ev.unfinished && !ev.cut_off && answer
            && chatScope.campaign_id === campaignScope.campaign_id && chatScope.role === campaignScope.role) {
          lastCampaignAnswer = { ...chatScope, answer };
        }
        render();
        showSources(sourcesEl, ev);
        const secs = Math.round((Date.now() - started) / 1000);
        meta.textContent = ev.cut_off
          ? `${nameOf(model)} was stopped after ${secs} s because the answer reached the length limit. Keep going, or raise the limit below.`
          : ev.unfinished
            ? (ev.sources?.length ? `${nameOf(model)} didn't finish an answer. Try asking again, or open the articles it read below.`
              : ev.seen?.length ? `${nameOf(model)} didn't finish an answer. Try asking again, or open one of the search results below.`
              : `${nameOf(model)} didn't write an answer. Try asking again.`)
            : `Answered by ${nameOf(model)} in ${secs} s`;
        meta.title = ev.seconds ? `${ev.tokens} tokens at ${Math.round(ev.tokens / ev.seconds)} tokens per second` : "";
        if (ev.cut_off) {
          const more = document.createElement("button");
          more.type = "button";
          more.className = "ghost keep-going";
          more.textContent = "Keep going";
          more.onclick = () => { if (busy) return; more.remove(); ask("Please continue exactly where you stopped."); };
          reasoning.after(more);
        }
        announce(`Answer ready from ${nameOf(model)}.`);
      }
    }
  } catch (err) {
    failed = true;
    if (err instanceof StaleTab) { /* banner shown */ }
    // Notes go in the meta line: a pending render() would wipe anything added to the answer itself.
    else if (err.name === "AbortError" && answered) {
      failed = false;
      if (remembered.querySelector(".memory-checking")) memoryNote(remembered, chatScope.campaign_id
        ? "Stopped saving the campaign note. Check Campaigns for any saved record."
        : "Stopped updating memory. Anything it already saved is in Memory.", !chatScope.campaign_id);
    } else if (err.name === "AbortError") { meta.textContent = "Stopped."; stopped = true; }
    else { meta.textContent = `Couldn't get an answer: ${err.message || err}`; meta.classList.add("error"); }
  } finally {
    clearInterval(tick);
    endThought();
    reasonStatus(true);
    memoryChecking(msg, false);
    if (changes.length) announce(changes.join(". "));
    summary.textContent = steps ? `How it found this (${steps} step${steps === 1 ? "" : "s"})` : "Details";
    how.open = false;
    if (!steps) how.hidden = true;
    answerEl.classList.remove("cursor");
    setBusy(null);
    if (failed) loadStatus();
    else if (!isLoaded(model)) state.loaded = [...(state.loaded || []), model.replace(/:latest$/, "")];
  }
}

function showSources(el, ev) {
  el.innerHTML = "";
  const read = ev.sources || [], seen = ev.seen || [], webSearches = ev.web_searches || [], webResults = ev.web_results || [];
  if (read.length) {
    el.insertAdjacentHTML("beforeend", `<div class="label">Sources it read · click to open</div>`);
    for (const s of read) el.appendChild(sourceButton(s, "The answer used this part", true));
  } else if (seen.length) {
    el.insertAdjacentHTML("beforeend", `<div class="label">It searched, but didn't open any of these · click to read them</div>`);
    for (const s of seen.slice(0, 5)) el.appendChild(sourceButton(s, "This matched the search", true));
  } else if (!webSearches.length && state?.library) {
    el.insertAdjacentHTML("beforeend", `<div class="memory-note">This answer came from what the AI already knows, not the library,
      so there's no source to check. Ask “look that up” to get one.</div>`);
  } else if (!webSearches.length) {
    el.insertAdjacentHTML("beforeend", `<div class="memory-note">No library installed yet, so this answer came from what the AI
      already knows, with no source to check.</div>`);
  }
  const rest = read.length ? seen : seen.slice(5);
  if (rest.length) {
    const more = document.createElement("details");
    more.className = "more";
    more.innerHTML = `<summary>Other search results (${rest.length})</summary>`;
    const wrap = document.createElement("div");
    wrap.className = "sources";
    for (const s of rest.slice(0, 15)) wrap.appendChild(sourceButton(s, "This matched the search", false));
    more.appendChild(wrap);
    el.appendChild(more);
  }
  if (webSearches.length) {
    const summary = document.createElement("div");
    summary.className = "memory-note";
    const failed = webSearches.filter((search) => search.error);
    const completed = webSearches.length - failed.length;
    summary.textContent = webResults.length ? "The AI searched online. These are search results it saw; check them yourself."
      : completed ? "The AI searched online but found no results."
      : "The AI tried to search online, but the search failed.";
    if (failed.length && completed) summary.textContent += " Some online searches failed.";
    if (failed.length) summary.textContent += ` ${failed.map((search) => search.error).join(" ")}`;
    el.appendChild(summary);
    for (const result of webResults) {
      let url;
      try { url = new URL(result.url); } catch { continue; }
      if (!["http:", "https:"].includes(url.protocol)) continue;
      const link = document.createElement("a");
      link.className = "chip";
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = result.title;
      el.appendChild(link);
    }
  }
}

// After the answer, the AI takes a moment to update its notes about the person; Send waits for it.
function memoryChecking(msg, on, text = "Updating memory…") {
  msg.querySelector(".memory-checking")?.remove();
  if (on) {
    const status = document.createElement("div");
    status.className = "memory-checking";
    status.textContent = text;
    msg.querySelector(".remembered").appendChild(status);
  }
}

function seeMemoryButton() {
  const see = document.createElement("button");
  see.type = "button";
  see.className = "link";
  see.textContent = "See memory";
  see.onclick = () => openMemory();
  return see;
}

// A short line about the memory step under the answer (it failed, or was stopped), optionally with See memory.
function memoryNote(el, text, withLink = false) {
  const row = document.createElement("div");
  row.className = "memory-saved";
  row.append(text);
  if (withLink) row.append(" ", seeMemoryButton());
  el.appendChild(row);
}

// A note the AI saved, changed or deleted after answering, with Undo and a way to see all of them. Returns its text.
function showRemembered(el, ev) {
  if (memoryDialog.open) memoryChangedWhileOpen();
  const row = document.createElement("div");
  row.className = "memory-saved";
  const text = document.createElement("span");
  const said = { add: `Remembered: “${ev.note}”`, change: `Updated a memory: “${ev.note}”`, delete: `Forgot: “${ev.old}”`,
                 full: `Memory is full, so it didn't save “${ev.note}”. Delete notes you don't need in Memory.` };
  text.textContent = said[ev.action] || "Changed its memory";
  if (ev.action === "full") {
    row.append(text, " ", seeMemoryButton());
    el.appendChild(row);
    return text.textContent;
  }
  const sep = document.createTextNode(" · ");
  const undo = document.createElement("button");
  undo.type = "button";
  undo.className = "link";
  undo.textContent = "Undo";
  undo.onclick = async () => {
    undo.disabled = true;
    try {
      const resp = await api("/api/memory/undo", { method: "POST", body: JSON.stringify(ev) });
      if (!resp.ok) throw new Error();
      text.textContent = { add: `Undone: it won't remember “${ev.note}”`, change: `Undone: back to “${ev.old}”`,
                           delete: `Undone: it remembers “${ev.old}” again` }[ev.action];
      undo.remove();
      sep.remove();
    } catch (err) {
      if (!(err instanceof StaleTab)) {
        text.textContent = `${said[ev.action]}. Couldn't undo it here, maybe because the note was edited since; change it in Memory.`;
        undo.remove();
        sep.remove();
      } else undo.disabled = false;
    }
  };
  row.append(text, sep, undo, " · ", seeMemoryButton());
  el.appendChild(row);
  return text.textContent;
}

// ---------- reader ----------
function showReader(opener) {
  if (opener) lastFocus = opener;
  els.reader.hidden = false;
  els.layout.classList.add("with-reader");
}
function hideReader() {
  els.reader.hidden = true;
  els.layout.classList.remove("with-reader");
  if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
}

async function openArticle(id, how = "This matched the search", opener = null) {
  const request = ++readerRequest;
  showReader(opener);
  els.readerBody.innerHTML = `<p class="meta">Opening…</p>`;
  let doc;
  try {
    const resp = await api(`/api/article?id=${encodeURIComponent(id)}`);
    if (!resp.ok) throw new Error();
    doc = await resp.json();
  } catch {
    if (request === readerRequest) els.readerBody.innerHTML = `<p class="error">Couldn't open that source.</p>`;
    return;
  }
  if (request !== readerRequest) return;  // a newer source was opened meanwhile
  let html = `<div class="doc-head"><h2 id="doc-title" tabindex="-1">${esc(doc.title)}</h2>
    <div class="src-line">${esc(doc.source)}${doc.official ? ' <span class="official" title="Official D&D rules source; not an endorsement of this app.">Official</span>' : ""}${doc.url ? " · " + esc(doc.url) : ""}</div>
    ${doc.license ? `<div class="src-line license">License: ${linkify(doc.license)}</div>` : ""}</div>`;
  for (const part of doc.parts) {
    const cited = part.id === doc.focus;
    html += `<section class="${cited ? "cited" : ""}">${cited ? `<div class="cited-label">${esc(how)}</div>` : ""}${md(part.text)}</section>`;
  }
  els.readerBody.innerHTML = html;
  const target = els.readerBody.querySelector("section.cited");
  if (target && doc.parts[0].id !== doc.focus) {
    target.style.scrollMarginTop = `${els.readerBody.querySelector(".doc-head").offsetHeight + 8}px`;  // clear of the sticky title
    target.scrollIntoView({ block: "start" });
  }
  else els.readerBody.scrollTop = 0;
  if (opener) $("doc-title").focus({ preventScroll: true });
}

async function searchLibrary(q) {
  const request = ++readerRequest;
  showReader(els.search);
  els.readerBody.innerHTML = `<p class="meta">Searching…</p>`;
  let results = [];
  try { results = (await (await api(`/api/search?q=${encodeURIComponent(q)}`)).json()).results; } catch { /* below */ }
  if (request !== readerRequest) return;
  els.readerBody.innerHTML = results.length
    ? `<p class="meta">${results.length} results for “${esc(q)}”</p>` + results.map((r) => `<button type="button" class="result" data-id="${r.id}">
        <span class="r-title">${esc(r.title)}</span><span class="r-src">${esc(r.source)}${r.official ? ' <span class="official" title="Official D&D rules source; not an endorsement of this app.">Official</span>' : ""}</span>
        <span class="r-snip">${esc(r.snippet)}</span></button>`).join("")
    : `<p class="meta">Nothing found for “${esc(q)}”. Try fewer or different words.</p>`;
  for (const el of els.readerBody.querySelectorAll(".result")) el.onclick = () => openArticle(+el.dataset.id, "This matched your search", el);
}

// ---------- wiring ----------
function autosize() {
  els.input.style.height = "auto";
  els.input.style.height = Math.min(els.input.scrollHeight, 200) + "px";
}
els.composer.onsubmit = (e) => {
  e.preventDefault();
  if (busy) { busy.abort(); return; }  // the button reads "Stop" while an answer streams
  const text = els.input.value;
  els.input.value = "";
  autosize();
  ask(text);
};
els.input.onkeydown = (e) => {
  if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
  e.preventDefault();
  if (!busy) els.composer.requestSubmit();  // Enter never stops an answer; only the Stop button does
};
els.input.oninput = autosize;
for (const b of document.querySelectorAll(".example")) b.onclick = () => ask(b.textContent);
els.length.value = recall("length") || "normal";
els.reasoning.value = recall("reasoning") || "off";
if (!els.reasoning.value) els.reasoning.value = "off";  // a value saved by a version with other choices
const lengthNote = () => {  // warns when a limit is off: a stuck model then runs until Stop
  const lines = [];
  if (els.reasoning.value === "none") lines.push("With no reasoning limit, a model can get stuck reasoning in circles and keep going until you press Stop.");
  if (els.length.value === "none") lines.push("With no length limit, a model stuck repeating itself keeps going until you press Stop.");
  $("length-note").textContent = lines.join(" ");
  $("length-note").hidden = !lines.length;
};
els.length.onchange = () => { remember("length", els.length.value); lengthNote(); };
els.reasoning.onchange = () => { remember("reasoning", els.reasoning.value); lengthNote(); };
lengthNote();
els.searchForm.onsubmit = (e) => { e.preventDefault(); if (els.search.value.trim()) searchLibrary(els.search.value.trim()); };
els.libraryBtn.onclick = () => { showReader(els.libraryBtn); els.search.focus(); };
$("close-reader").onclick = hideReader;
els.reader.onkeydown = (e) => { if (e.key === "Escape") hideReader(); };
$("new-chat").onclick = () => { newChat(); els.input.focus(); };
$("model-btn").onclick = openModels;
$("close-models").onclick = () => els.dialog.close();

// ---------- the person's own files ----------
const FILE_TYPES = [".pdf", ".docx", ".odt", ".epub", ".html", ".htm", ".txt", ".md", ".markdown", ".csv"];
const CANT_READ = "The assistant can't read this kind of file. It reads PDF, Word, EPUB, web pages and text files.";
const filesDialog = $("files-dialog");
let myFiles = null;        // last /api/myfiles
let filesTimer = null, filesSig = "", filesChecks = 0, adding = 0;
let fileNotes = [];        // what happened to the files just added or removed: {text, error}
let addedNames = [];       // files added since the window opened, reported in one line
let fileAsks = [];         // files whose name is taken, waiting for Replace it or Keep both: {file, name}

const readable = (name) => FILE_TYPES.some((t) => name.toLowerCase().endsWith(t));
const trashName = () => (state?.machine.os === "Windows" ? "Recycle Bin" : "Trash");

function openFiles() {
  fileNotes = [];
  addedNames = [];
  filesSig = "";
  if (!filesDialog.open) filesDialog.showModal();
  refreshFiles(true);
}

async function refreshFiles(check = false) {
  clearTimeout(filesTimer);
  try { myFiles = await (await api(`/api/myfiles${check ? "?check=1" : ""}`)).json(); } catch { return; }
  if (check) filesChecks = 3;  // the check runs in the background, so look again a few times
  renderFiles();
  if (filesDialog.open && (myFiles.busy || adding || filesChecks-- > 0)) filesTimer = setTimeout(refreshFiles, 1000);
  else loadStatus();  // the count at the top
}

function renderFiles() {
  const f = myFiles || { items: [] };
  $("files-status").textContent = adding ? `Adding ${adding === 1 ? "a file" : `${adding} files`}…`
    : f.busy && f.doing ? `Reading ${f.doing} (${f.done + 1} of ${f.total})… Big files take a minute or two.` : "";
  const added = addedNames.length > 3 ? `${addedNames.slice(0, 3).join(", ")} and ${addedNames.length - 3} more` : addedNames.join(", ");
  $("files-notes").innerHTML = (added ? `<p class="meta">Added ${esc(added)}.</p>` : "")
    + fileNotes.map((n) => `<p class="${n.error ? "error" : "meta"}">${esc(n.text)}</p>`).join("");
  $("files-ask").hidden = !fileAsks.length;
  if (fileAsks.length) $("files-ask-text").textContent = `You already have a file called “${fileAsks[0].name}”. Replace it with this one?`;
  $("files-folder").textContent = f.folder
    ? `They're kept in ${f.folder}. Files you put in that folder, or change there, are picked up on their own.` : "";
  const sig = JSON.stringify(f.items);
  if (sig === filesSig) return;  // rebuilding the list would undo a half-confirmed Remove
  filesSig = sig;
  $("files-list").innerHTML = f.items.length ? f.items.map((it) => `<li>
      <div class="f-main"><div class="f-title">${esc(it.title || it.name)}</div>
        <div class="meta">${it.title && it.title !== it.name ? `${esc(it.name)} · ` : ""}${it.status === "ready" ? "Ready: the AI searches it" : "The AI can't search this one"}</div>
        ${it.error ? `<div class="error">${esc(it.error)}</div>` : ""}</div>
      <button class="ghost" type="button" data-name="${esc(it.name)}">Remove</button></li>`).join("")
    : `<li class="empty meta">No files yet.</li>`;
  for (const b of $("files-list").querySelectorAll("button[data-name]")) b.onclick = () => removeFile(b.dataset.name, b);
}

async function sendFile(file, how = "") {  // how: "" (ask if the name is taken), "&keep=1" or "&replace=<name>"
  adding++;
  renderFiles();
  try {
    const resp = await api(`/api/myfiles/add?name=${encodeURIComponent(file.name)}${how}`,
      { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
    const out = await resp.json();
    if (resp.status === 409) fileAsks.push({ file, name: out.name || file.name });
    else if (!resp.ok) fileNotes.push({ error: true, text: `${file.name}: ${out.error || "couldn't add it."}` });
    else if (out.duplicate || out.unchanged) fileNotes.push({ text: `${out.name} is already in your files.` });
    else if (out.replaced) fileNotes.push({ text: `Replaced ${out.replaced} with the new version. The old one is in the ${trashName()}.` });
    else addedNames.push(out.name);
  } catch (err) {
    if (!(err instanceof StaleTab)) fileNotes.push({ error: true, text: `${file.name}: couldn't add it. Is the assistant still running?` });
  } finally {
    adding--;
    renderFiles();
  }
}

async function addFiles(list, notes = []) {
  const chosen = [...list];
  if (!filesDialog.open) openFiles();
  fileNotes.push(...notes);
  const taken = new Set((myFiles?.items || []).map((it) => it.name));
  for (const file of chosen) {
    if (!readable(file.name)) fileNotes.push({ error: true, text: `${file.name}: ${CANT_READ}` });
    else if (taken.has(file.name)) fileAsks.push({ file, name: file.name });
    else await sendFile(file);
  }
  renderFiles();
  refreshFiles(true);
}

async function answerAsk(how) {
  const ask = fileAsks.shift();
  renderFiles();
  if (ask && how) await sendFile(ask.file, how === "replace" ? `&replace=${encodeURIComponent(ask.name)}` : "&keep=1");
  refreshFiles(true);
}

async function removeFile(name, btn) {
  if (!confirmClick(btn, `Click again to move it to the ${trashName()}`)) return;
  try {
    const resp = await api("/api/myfiles/remove", { method: "POST", body: JSON.stringify({ name }) });
    fileNotes.push(resp.ok ? { text: `Removed ${name}. It's in the ${trashName()} if you want it back.` }
      : { error: true, text: (await resp.json()).error });
  } catch { /* a stale page shows its own banner */ }
  refreshFiles(true);
}

$("files-btn").onclick = openFiles;
$("close-files").onclick = () => filesDialog.close();
filesDialog.onclick = (e) => { if (e.target === filesDialog) filesDialog.close(); };
filesDialog.addEventListener("close", () => clearTimeout(filesTimer));
$("choose-files").onclick = () => $("file-input").click();
$("file-input").onchange = (e) => { addFiles(e.target.files); e.target.value = ""; };
$("open-folder").onclick = () => api("/api/myfiles/open", { method: "POST", body: "{}" }).catch(() => {});
$("files-move").onclick = async () => {
  const folder = await chooseFolder(myFiles?.folder || state?.files_dir, "Which folder are your files in?");
  if (!folder) return;
  const resp = await api("/api/myfiles/folder", { method: "POST", body: JSON.stringify({ folder }) }).catch(() => null);
  const out = resp ? await resp.json().catch(() => ({})) : {};
  $("files-move-status").textContent = !resp ? "" : resp.ok
    ? "The assistant now searches the files in that folder. The files in the old folder stay where they were."
    : out.error || "Couldn't use that folder.";
  $("files-move-status").className = resp && !resp.ok ? "error" : "meta";
  filesSig = "";
  refreshFiles(true);
};
$("ask-replace").onclick = () => answerAsk("replace");
$("ask-keep").onclick = () => answerAsk("keep");
$("ask-skip").onclick = () => answerAsk(null);

// Files dropped anywhere on the window are added to Your files (instead of the window opening them).
const dragsFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
let dragDepth = 0;
function showDrop(on) {
  $("drop-overlay").hidden = !on || filesDialog.open;
  $("dropzone").classList.toggle("over", on && filesDialog.open);
}
document.addEventListener("dragenter", (e) => { if (dragsFiles(e)) { e.preventDefault(); dragDepth++; showDrop(true); } });
document.addEventListener("dragover", (e) => { if (dragsFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
document.addEventListener("dragleave", (e) => { if (dragsFiles(e) && --dragDepth <= 0) { dragDepth = 0; showDrop(false); } });
document.addEventListener("drop", (e) => {
  if (!dragsFiles(e)) return;
  e.preventDefault();
  dragDepth = 0;
  showDrop(false);
  const folders = new Set([...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter((en) => en?.isDirectory).map((en) => en.name));
  addFiles([...e.dataTransfer.files].filter((f) => !folders.has(f.name)), [...folders].map((name) =>
    ({ error: true, text: `${name} is a folder. To add a whole folder, click Open the folder and put it there.` })));
});

// ---------- version display ----------
function renderVersion() {
  $("version-line").hidden = !state.version;
  $("version-text").textContent = `Version ${state.version}` + (state.dev ? ` · dev copy: ${state.dev}` : "");
  $("dev-badge").hidden = !state.dev;  // a copy for trying changes before they ship (bin/dev)
  $("dev-badge").title = state.dev ? `Dev copy: ${state.dev}` : "";
}

// ---------- app updates ----------
const updatesDialog = $("updates-dialog");
let updateInfo = null, updateMessage = "", checkingUpdates = false, startingUpdate = false;

function renderUpdates() {
  const available = state?.update?.app;
  $("updates-btn").textContent = available ? `App update available (${available})` : "Updates";
  if (!updatesDialog.open) return;
  const job = jobFor("app-update");
  let html = `<p>Installed version: ${esc(updateInfo?.version || state?.version || "unknown")}</p>`;
  if (updateInfo?.failed) html += `<p class="error">The previous update failed: ${esc(updateInfo.failed)}</p>`;
  if (updateMessage) html += `<p class="error">${esc(updateMessage)}</p>`;
  if (checkingUpdates) {
    html += "<p>Checking for updates…</p>";
  } else if (updateInfo?.app) {
    const app = updateInfo.app;
    html += `<p>Version ${esc(app.version)} is available (${sizeText(app.gb)}).</p>`;
    if (app.notes?.length) html += `<ul>${app.notes.map((note) => `<li>${esc(note)}</li>`).join("")}</ul>`;
    if (busyJob(job)) html += progressHTML(job, "Downloading the update…", "App update");
    else if (job?.status === "done") html += "<p>Restarting the assistant…</p>";
    else {
      if (job?.status === "error") html += `<p class="error">${esc(job.error)}</p>`;
      if (app.blocker) html += `<p>${esc(app.blocker)}</p>`;
      else html += `<button id="install-update" class="primary" type="button"${startingUpdate ? " disabled" : ""}>Download and install update</button>`;
    }
  } else if (updateInfo?.error) {
    html += `<p class="error">${updateInfo.error === "offline" ? "Couldn't check for updates. Check your internet connection."
      : "Couldn't check for updates. Try again later."}</p>`;
  } else if (updateInfo) {
    html += "<p>The app is up to date.</p>";
  }
  const body = $("updates-body");
  if (body.dataset.sig !== html) {
    body.dataset.sig = html;
    body.innerHTML = html;
  }
  $("check-updates").disabled = checkingUpdates || startingUpdate || busyJob(job) || job?.status === "done";
  const install = $("install-update");
  if (install) install.onclick = installUpdate;
}

async function checkAppUpdates(force = false) {
  if (checkingUpdates) return;
  checkingUpdates = true;
  updateMessage = "";
  renderUpdates();
  try {
    const resp = await api(`/api/updates${force ? "?check=1" : ""}`);
    if (!resp.ok) throw new Error("Update check failed");
    const info = await resp.json();
    if (!info.failed && updateInfo?.failed) info.failed = updateInfo.failed;
    updateInfo = info;
  } catch (err) {
    if (!(err instanceof StaleTab)) updateMessage = "Couldn't check for updates. Try again.";
  } finally {
    checkingUpdates = false;
    renderUpdates();
    loadStatus();
  }
}

async function installUpdate() {
  if (startingUpdate) return;
  startingUpdate = true;
  updateMessage = "";
  renderUpdates();
  try {
    const resp = await api("/api/update/app", { method: "POST", body: "{}" });
    if (!resp.ok) updateMessage = (await resp.json()).error || "Couldn't start the update. Check again and retry.";
  } catch (err) {
    if (!(err instanceof StaleTab)) updateMessage = "Couldn't start the update. Try again.";
  }
  await loadStatus();
  startingUpdate = false;
  renderUpdates();
}

$("updates-btn").onclick = () => { updatesDialog.showModal(); checkAppUpdates(); };
$("close-updates").onclick = () => updatesDialog.close();
$("check-updates").onclick = () => checkAppUpdates(true);

// ---------- memory: the AI's notes about the person, viewable and editable ----------
const memoryDialog = $("memory-dialog");
let memoryBase = "", memoryMax = 6000;  // memoryBase: the notes as last loaded or saved
const noteLines = (text) => text.split("\n").map((l) => l.trim()).filter(Boolean);

function memoryCount() {
  const lines = noteLines($("memory-text").value);
  const chars = lines.reduce((n, l) => n + l.length + 1, 0);
  const over = chars > memoryMax;
  $("memory-count").textContent = lines.length
    ? `${lines.length} note${lines.length === 1 ? "" : "s"} · ${chars.toLocaleString()} of ${memoryMax.toLocaleString()} characters`
    : "";
  $("memory-count").classList.toggle("error", over);
  $("memory-save").disabled = over;
}

// Edits not yet saved are kept when the window closes, and are there again when it reopens.
const memoryEdited = () => $("memory-text").value.trim() !== memoryBase.trim();

async function openMemory() {
  $("memory-status").textContent = "";
  try {
    const m = await (await api("/api/memory")).json();
    memoryMax = m.max_chars;
    $("memory-writes").checked = m.ai_writes;
    if (memoryEdited()) {
      $("memory-status").textContent = "These are your unsaved changes. Save keeps them, along with anything the AI changed since.";
    } else {
      memoryBase = m.text;
      $("memory-text").value = m.text;
    }
  } catch (err) {
    if (!(err instanceof StaleTab)) $("memory-status").textContent = "Couldn't load the memory.";
  }
  memoryCount();
  if (!memoryDialog.open) memoryDialog.showModal();
}

// The AI changed its notes while the window is open: show them if nothing was edited, else say Save will merge.
async function memoryChangedWhileOpen() {
  if (!memoryEdited()) return openMemory();
  $("memory-status").textContent = "The AI just changed its notes. Save keeps your edits and its changes.";
}

async function saveMemory(text, done) {
  $("memory-status").textContent = "Saving…";
  try {
    const resp = await api("/api/memory", { method: "POST", body: JSON.stringify({ text, base: memoryBase }) });
    const m = await resp.json();
    if (!resp.ok) { $("memory-status").textContent = m.error || "Couldn't save."; return; }
    memoryBase = m.text;
    $("memory-text").value = m.text;
    const n = (k) => (k === 1 ? "a note" : `${k} notes`);
    const kept = m.kept.length ? ` Also kept ${n(m.kept.length)} the AI saved while you were editing.` : "";
    const dropped = m.dropped.length ? ` Left out ${n(m.dropped.length)} the AI deleted or changed meanwhile.` : "";
    $("memory-status").textContent = done + kept + dropped;
  } catch (err) {
    $("memory-status").textContent = err instanceof StaleTab
      ? "Not saved: the assistant restarted. Copy your edits, then reload the page."
      : "Couldn't save. Is the assistant still running?";
  }
  memoryCount();
}

$("memory-btn").onclick = openMemory;
$("close-memory").onclick = () => memoryDialog.close();
$("memory-text").oninput = memoryCount;
$("memory-save").onclick = () => saveMemory($("memory-text").value, "Saved. Used from your next question.");
$("memory-clear").onclick = (e) => {
  if (!confirmClick(e.currentTarget, "Click again to delete every note")) return;
  saveMemory("", "Deleted all notes.");
};
$("memory-writes").onchange = async (e) => {
  const on = e.target.checked;
  try {
    const resp = await api("/api/memory/ai-writes", { method: "POST", body: JSON.stringify({ on }) });
    const m = await resp.json();
    if (!resp.ok) { e.target.checked = !on; $("memory-status").textContent = m.error || "Couldn't change that."; return; }
    e.target.checked = m.ai_writes;
    $("memory-status").textContent = m.ai_writes ? "The AI can add and change notes again."
      : "The AI won't add or change notes now. It still reads the ones here.";
  } catch (err) {
    e.target.checked = !on;
    if (!(err instanceof StaleTab)) $("memory-status").textContent = "Couldn't change that. Is the assistant still running?";
  }
};

// ---------- the AI's instructions, viewable and editable ----------
const webSearchDialog = $("web-search-dialog");
$("web-search-btn").onclick = async () => {
  $("tavily-key").value = "";
  $("web-search-status").textContent = "";
  webSearchDialog.showModal();
  try {
    const resp = await api("/api/web-search");
    const info = await resp.json();
    if (!resp.ok) throw new Error(info.error || "Couldn't load online search settings.");
    $("web-search-status").textContent = !info.enabled ? "Online search is disabled by ENABLE_WEB_SEARCH."
      : info.provider !== "tavily" ? `Search provider: ${info.provider} (set in the environment). ${info.available ? "Search is available." : "An API key is required."}`
      : info.environment ? "Using TAVILY_API_KEY from the environment."
      : info.configured ? "A key is saved. Enter a new key to replace it." : "No key saved yet.";
  } catch (e) { $("web-search-status").textContent = e.message || "Couldn't load online search settings."; }
};
async function saveWebSearch(body) {
  try {
    const resp = await api("/api/web-search", { method: "POST", body: JSON.stringify(body) });
    const result = await resp.json();
    if (!resp.ok) throw new Error(result.error || "Couldn't save the key.");
    $("tavily-key").value = "";
    $("web-search-status").textContent = result.configured ? "Key saved." : "Key removed.";
  } catch (e) { $("web-search-status").textContent = e.message || "Couldn't save the key."; }
}
$("web-search-save").onclick = () => saveWebSearch({ key: $("tavily-key").value });
$("web-search-remove").onclick = () => saveWebSearch({ remove: true });
$("close-web-search").onclick = () => { $("tavily-key").value = ""; webSearchDialog.close(); };

let promptDefault = "";
$("prompt-btn").onclick = async () => {
  $("prompt-status").textContent = "";
  try {
    const p = await (await api("/api/prompt")).json();
    promptDefault = p.default;
    $("prompt-text").value = p.custom || p.default;
    $("prompt-status").textContent = p.custom ? "Using your edited instructions." : "Using the original instructions.";
  } catch {
    $("prompt-status").textContent = "Couldn't load the instructions.";
  }
  $("prompt-dialog").showModal();
};
async function savePrompt(body, done) {
  try {
    const p = await (await api("/api/prompt", { method: "POST", body: JSON.stringify(body) })).json();
    $("prompt-text").value = p.custom || promptDefault;
    $("prompt-status").textContent = done;
  } catch {
    $("prompt-status").textContent = "Couldn't save. Is the assistant still running?";
  }
}
$("prompt-save").onclick = () => {
  const text = $("prompt-text").value.trim();
  savePrompt(text === promptDefault.trim() ? { reset: true } : { text }, "Saved. Used from your next question.");
};
$("prompt-reset").onclick = () => savePrompt({ reset: true }, "Back to the original instructions.");
$("close-prompt").onclick = () => $("prompt-dialog").close();
els.dialog.onclick = (e) => { if (e.target === els.dialog) els.dialog.close(); };  // click outside closes
$("quit").onclick = async (e) => {
  if (!confirmClick(e.currentTarget, "Click again to quit")) return;
  try { await api("/api/quit", { method: "POST", body: "{}" }); } catch { /* already stopped */ }
  clearTimeout(pollTimer);
  document.body.innerHTML = `<div class="welcome" style="max-width:640px;margin:10vh auto;padding:0 16px">
    <h1>The assistant has stopped.</h1><p>You can close this window. Open the D&amp;D 2024 Rules Assistant again to start it.</p></div>`;
};
loadStatus();
els.input.focus();
