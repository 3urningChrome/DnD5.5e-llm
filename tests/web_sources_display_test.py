"""Check the answer's online-search summary without running the web app."""
import os
import shutil
import subprocess
import sys

node = shutil.which("node")
if not node:
    print("SKIP online source display checks (Node.js not installed)")
    sys.exit(0)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
script = r"""
const fs = require("fs"), assert = require("assert");
const source = fs.readFileSync(process.argv[1], "utf8");
const code = source.slice(source.indexOf("function showSources("), source.indexOf("// After the answer"));
class Element {
  constructor() { this.children = []; this.textContent = ""; this.innerHTML = ""; }
  appendChild(child) { this.children.push(child); return child; }
  insertAdjacentHTML(where, html) { this.children.push({textContent: html}); }
}
global.document = {createElement: () => new Element()};
global.state = {library: true};
global.sourceButton = (s) => ({textContent: s.title});
eval(code);
function display(ev) {
  const el = new Element();
  showSources(el, ev);
  return el.children;
}
const online = [{query: "news", error: null, result_count: 1}];
const result = [{title: "News", url: "https://example.test/news"}];
let items = display({web_searches: online, web_results: result});
assert(items.some(x => x.textContent.includes("searched online")));
assert(!items.some(x => x.textContent.includes("already knows")));
assert(items.some(x => x.href === "https://example.test/news"));
items = display({sources: [{title: "Library"}], web_searches: online, web_results: result});
assert(items.some(x => x.textContent === "Library") && items.some(x => x.textContent === "News"));
items = display({web_searches: [{query: "news", error: "No connection", result_count: 0}]});
assert(items.some(x => x.textContent.includes("search failed") && x.textContent.includes("No connection")));
items = display({web_searches: [{query: "news", error: null, result_count: 0}]});
assert(items.some(x => x.textContent.includes("found no results")));
items = display({});
assert(items.some(x => x.textContent.includes("already knows")));
items = display({web_searches: online, web_results: [{title: "Bad", url: "javascript:alert(1)"}]});
assert(!items.some(x => x.href));
"""
subprocess.run([node, "-e", script, os.path.join(root, "app", "static", "app.js")], check=True)
print("all passed")
