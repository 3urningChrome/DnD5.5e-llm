"""Exercise the app update controls without a browser or network."""
import os
import shutil
import subprocess
import sys

node = shutil.which("node")
if not node:
    print("SKIP app update display checks (Node.js not installed)")
    sys.exit(0)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
script = r"""
const fs = require("fs"), assert = require("assert");
const source = fs.readFileSync(process.argv[1], "utf8");
const code = source.slice(source.indexOf("// ---------- app updates ----------"),
                          source.indexOf("// ---------- memory:"));
const elements = {};
global.$ = id => elements[id] ||= {
  open: false, textContent: "", innerHTML: "", disabled: false, dataset: {},
  showModal() { this.open = true; }, close() { this.open = false; }
};
global.state = {version: "1.0", update: {app: "1.1"}, downloads: []};
global.jobFor = key => state.downloads.find(job => job.key === key);
global.busyJob = job => job && ["starting", "downloading", "unpacking"].includes(job.status);
global.sizeText = gb => `${gb} GB`;
global.esc = s => String(s ?? "").replaceAll("<", "&lt;");
global.progressHTML = () => "Downloading progress";
global.StaleTab = class extends Error {};
let requests = [], reply = {version: "1.0", app: {version: "1.1", gb: 0.1, notes: ["<note>"]}};
global.api = async (path, opts) => {
  requests.push([path, opts]);
  return {ok: true, json: async () => reply};
};
global.loadStatus = async () => {};
eval(code);
(async () => {
  $("updates-btn").onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert($("updates-btn").textContent.includes("1.1"));
  assert($("updates-body").innerHTML.includes("&lt;note>"));
  assert($("updates-body").innerHTML.includes("install-update"));
  await $("install-update").onclick();
  assert(requests.some(([path, opts]) => path === "/api/update/app" && opts.method === "POST"));
  state.downloads = [{key: "app-update", status: "downloading"}];
  renderUpdates();
  assert($("updates-body").innerHTML.includes("Downloading progress"));
  state.downloads = [{key: "app-update", status: "error", error: "Download failed"}];
  renderUpdates();
  assert($("updates-body").innerHTML.includes("Download failed"));
  state.downloads = [];
  reply = {version: "1.0", app: {version: "1.1", gb: 0.1, blocker: "Source copy"}};
  await $("check-updates").onclick();
  assert(requests.some(([path]) => path === "/api/updates?check=1"));
  assert($("updates-body").innerHTML.includes("Source copy"));
  assert(!$("updates-body").innerHTML.includes("install-update"));
  reply = {version: "1.0", error: "offline"};
  await $("check-updates").onclick();
  assert($("updates-body").innerHTML.includes("internet connection"));
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
subprocess.run([node, "-e", script, os.path.join(root, "app", "static", "app.js")], check=True)
print("all passed")
