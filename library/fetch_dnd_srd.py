"""Fetch the official, Creative Commons-licensed D&D 2024 SRD 5.2.1.

Usage: python3 library/fetch_dnd_srd.py [--refresh]
The PDF is discovered from Wizards of the Coast's official SRD landing page and stored in
library.noindex/raw/dnd-srd/. The manifest records the edition, official attribution, URL, and SHA-256.
"""
import hashlib
from html.parser import HTMLParser
import json
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

LANDING_PAGE = "https://www.dndbeyond.com/srd"
EDITION = "SRD 5.2.1"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = (
    'This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") '
    "by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd."
)
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "library.noindex", "raw", "dnd-srd")
PDF_NAME = "srd-5.2.1.pdf"
USER_AGENT = "DnD5.5e-LLM-SRD-ingester/1.0 (official SRD source; contact repository maintainers)"


class PDFLinks(HTMLParser):
    """Collect PDF links whose visible label or URL identifies SRD 5.2.1."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            self.current = {"href": dict(attrs).get("href", ""), "text": []}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"].append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.current is not None:
            self.links.append((self.current["href"], " ".join(self.current["text"])))
            self.current = None


def official_pdf_url(html, page_url=LANDING_PAGE):
    parser = PDFLinks()
    parser.feed(html)
    candidates = []
    for href, label in parser.links:
        target = urljoin(page_url, href)
        parsed = urlparse(target)
        identity = f"{href} {label}".lower()
        host = (parsed.hostname or "").lower()
        if (parsed.scheme == "https" and (host == "dndbeyond.com" or host.endswith(".dndbeyond.com"))
                and ".pdf" in parsed.path.lower()
                and re.search(r"5[._-]2[._-]1", identity)):
            candidates.append(target)
    if len(set(candidates)) != 1:
        raise ValueError("could not identify exactly one official SRD 5.2.1 PDF link on the D&D Beyond page")
    return candidates[0]


def is_official_pdf_url(url):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return (parsed.scheme == "https" and (host == "dndbeyond.com" or host.endswith(".dndbeyond.com"))
            and ".pdf" in parsed.path.lower() and re.search(r"5[._-]2[._-]1", url.lower()))


def extract_pdf_text(data):
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("pdftotext is required to verify the SRD PDF; install Poppler's pdftotext utility")
    result = subprocess.run(
        [executable, "-q", "-enc", "UTF-8", "-", "-"],
        input=data, capture_output=True, check=True, timeout=600,
    )
    return result.stdout.decode("utf-8", "replace")


def verify_srd_pdf(data):
    if not data.startswith(b"%PDF"):
        raise ValueError("official SRD download is not a PDF")
    text = extract_pdf_text(data)
    if not re.search(r"System\s+Reference\s+Document\s+5\.2\.1", text, re.I):
        raise ValueError("downloaded PDF does not identify itself as SRD 5.2.1")
    return text


def main():
    os.makedirs(ROOT, exist_ok=True)
    pdf_path = os.path.join(ROOT, PDF_NAME)
    manifest_path = os.path.join(ROOT, "manifest.json")
    refresh = "--refresh" in sys.argv[1:]
    if os.path.exists(pdf_path) and not refresh:
        data = open(pdf_path, "rb").read()
        verify_srd_pdf(data)
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
        if not manifest or manifest[0].get("sha256") != hashlib.sha256(data).hexdigest():
            raise SystemExit("existing SRD PDF and manifest do not match; use --refresh to fetch again")
        print(f"verified existing {EDITION}: {pdf_path}")
        return

    pdf_url = None
    if refresh and os.path.exists(manifest_path):
        try:
            with open(manifest_path, encoding="utf-8") as f:
                previous = json.load(f)
            candidate = previous[0].get("download_url", "")
            if is_official_pdf_url(candidate):
                pdf_url = candidate
        except (OSError, ValueError, IndexError, AttributeError):
            pass
    if pdf_url is None:
        request = Request(LANDING_PAGE, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=60) as response:
            landing = response.read().decode("utf-8", "replace")
        pdf_url = official_pdf_url(landing)
    request = Request(pdf_url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response:
        data = response.read()
    verify_srd_pdf(data)
    with open(pdf_path, "wb") as f:
        f.write(data)
    item = {
        "file": PDF_NAME,
        "title": "D&D 2024 System Reference Document 5.2.1",
        "url": LANDING_PAGE,
        "download_url": pdf_url,
        "edition": EDITION,
        "publisher": "Wizards of the Coast LLC",
        "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump([item], f, indent=1)
        f.write("\n")
    print(f"fetched and verified {EDITION}: {pdf_path}")


if __name__ == "__main__":
    main()
