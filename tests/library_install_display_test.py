"""Exercise the missing-library controls without a browser or network."""
import os
import shutil
import subprocess
import sys

node = shutil.which("node")
if not node:
    print("SKIP library install display checks (Node.js not installed)")
    sys.exit(0)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
script = r"""
const fs = require("fs"), assert = require("assert");
const source = fs.readFileSync(process.argv[1], "utf8");
const html = fs.readFileSync(process.argv[2], "utf8");
assert(html.includes('id="library-install-btn"'));
const slice = (start, end) => source.slice(source.indexOf(start), source.indexOf(end));
const elements = {};
global.$ = id => elements[id] ||= {
  hidden: false, innerHTML: "", dataset: {}, open: false,
  showModal() { this.open = true; }, close() { this.open = false; },
  querySelectorAll(selector) {
    if (selector !== "button[data-pack]") return [];
    return [...this.innerHTML.matchAll(/data-pack="([^"]+)"/g)].map(match => ({dataset: {pack: match[1]}}));
  }
};
global.document = {activeElement: null};
global.els = {libraryBtn: $("library-btn")};
global.state = {
  models: [{model: "model"}], library: null, library_away: false, library_dir: "/library",
  my_files: {ready: 0}, packs: [{id: "dnd-2024", name: "SRD", about: "Open rules", gb: 0.005, disk_gb: 1}],
  disk_free_gb: 20, downloads: [], update: {}
};
global.packNames = {};
global.jobFor = key => state.downloads.find(job => job.key === key);
global.activeJobs = () => [];
global.busyJob = () => false;
global.esc = String;
global.sizeText = gb => `${gb} GB`;
global.timeText = () => "one minute";
global.TYPICAL_SPEED = 1;
global.isArmed = () => false;
global.armedKey = "";
global.StaleTab = class extends Error {};
let requests = [];
global.api = async (path, opts) => { requests.push([path, opts]); return {ok: true}; };
global.loadStatus = () => {};
global.announce = () => {};
const code = [
  slice("function renderLibraryControls()", "function schedulePoll()"),
  slice("async function startLibraryDownload", '$("library-update-btn").onclick'),
  slice("function renderLibraryMissing", "// ---------- first-run setup:"),
  slice('const libraryDialog = $("library-dialog")', "function renderReaderLibrary()"),
  source.match(/\$\("library-install-btn"\)\.onclick = .*;/)[0],
  `
  (async () => {
    renderLibraryControls();
    assert(!$("library-install-btn").hidden);
    assert(els.libraryBtn.hidden);
    renderLibraryMissing(false);
    assert($("library-missing").innerHTML.includes("Install a library"));
    $("library-install-btn").onclick();
    assert($("library-dialog").open);
    assert($("library-body").innerHTML.includes("Download SRD"));
    const button = $("library-body").querySelectorAll("button[data-pack]")[0];
    assert(button.onclick);
    button.onclick();
    await new Promise(resolve => setImmediate(resolve));
    assert.strictEqual(requests[0][0], "/api/library");
    assert.deepStrictEqual(JSON.parse(requests[0][1].body), {pack: "dnd-2024"});
    state.packs = [];
    state.packs_error = "offline";
    renderLibrary();
    assert($("library-body").innerHTML.includes("Connect to the internet"));
    state.library_away = true;
    renderLibraryMissing(false);
    assert($("library-missing").innerHTML.includes("plug the drive in"));
    state.my_files.ready = 2;
    renderLibraryControls();
    assert(!$("library-install-btn").hidden && !els.libraryBtn.hidden);
    state.library = {articles: 100, sources: 1, pack: "dnd-2024"};
    renderLibraryControls();
    assert($("library-install-btn").hidden && !els.libraryBtn.hidden);
  })().catch(err => { console.error(err); process.exitCode = 1; });
  `
].join("\n");
// Keep the generated pack buttons stable between rendering and the simulated click.
const body = $("library-body");
body.querySelectorAll = function(selector) {
  if (selector !== "button[data-pack]") return [];
  return this.buttons ||= [...this.innerHTML.matchAll(/data-pack="([^"]+)"/g)]
    .map(match => ({dataset: {pack: match[1]}}));
};
eval(code);
"""
subprocess.run([node, "-e", script, os.path.join(root, "app", "static", "app.js"),
                os.path.join(root, "app", "static", "index.html")], check=True)
print("all passed")
