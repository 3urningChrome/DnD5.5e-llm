"""Check Markdown display of model responses without running the web app."""
import os
import shutil
import subprocess
import sys

node = shutil.which("node")
if not node:
    print("SKIP Markdown display checks (Node.js not installed)")
    sys.exit(0)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
script = r"""
const fs = require("fs"), assert = require("assert");
const source = fs.readFileSync(process.argv[1], "utf8");
eval(source.slice(source.indexOf("function esc("), source.indexOf("// ---------- status, models")));

assert.strictEqual(md("First<br>Second<BR />Third"), "<p>First<br>Second<br>Third</p>");
assert.strictEqual(md("- First<br/>Second"), "<ul><li>First<br>Second</li></ul>");
assert.strictEqual(md("`<br>`\n```\n<br>\n```"), "<p><code>&lt;br&gt;</code></p><pre><code>&lt;br&gt;</code></pre>");
assert.strictEqual(md('<br><img src=x onerror="alert(1)">'), '<p><br>&lt;img src=x onerror=&quot;alert(1)&quot;&gt;</p>');
assert.strictEqual(md("First\nSecond"), "<p>First<br>Second</p>");
"""
subprocess.run([node, "-e", script, os.path.join(root, "app", "static", "app.js")], check=True)
print("all passed")
