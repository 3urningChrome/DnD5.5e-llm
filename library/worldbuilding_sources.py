"""Fetch and index pinned public-domain historical and folklore texts as inspiration, not game rules."""
import hashlib
import io
import os
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from urllib.request import urlopen

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "library.noindex", "raw")
XHTML = "{http://www.w3.org/1999/xhtml}"
EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"
SOURCES = {
    "indian-fairy-tales": {
        "repo": "joseph-jacobs_indian-fairy-tales",
        "revision": "8c10f7580ef7d94217afb98acde3212af56d406c",
        "sha256": "bb7479704d56ac4b7ea36088ff9ed94e87302f0b63e246ba550c263c45e70e9a",
        "label": "Indian Fairy Tales (Joseph Jacobs, 1892; folklore, not game rules)",
        "edition": "historical folklore",
        "license": ("Indian Fairy Tales by Joseph Jacobs (1892), Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "herodotus-histories": {
        "repo": "herodotus_histories_g-c-macaulay",
        "revision": "ace49670eda4360bc5b5fb0d4646a9c3830ed341",
        "sha256": "3123580f39ba4bcb62d4ca34e8c743c4978cff68285a32a3ee176993019edca2",
        "label": "Histories (Herodotus, Macaulay translation; ancient account, not game rules)",
        "edition": "ancient historical account",
        "license": ("Histories by Herodotus, translated by G. C. Macaulay (1904), Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": False,
    },
}


def verified(data, source):
    if hashlib.sha256(data).hexdigest() != source["sha256"]:
        raise ValueError(f"{source['repo']} archive checksum mismatch")
    return data


def fetch(key):
    source = SOURCES[key]
    os.makedirs(ROOT, exist_ok=True)
    path = os.path.join(ROOT, key + ".tar.gz")
    if os.path.exists(path):
        with open(path, "rb") as f:
            verified(f.read(), source)
        return path
    url = f"https://codeload.github.com/standardebooks/{source['repo']}/tar.gz/{source['revision']}"
    with urlopen(url, timeout=120) as response:
        data = verified(response.read(), source)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
            temporary = f.name
            f.write(data)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.remove(temporary)
    return path


def _text(element):
    def parts(node):
        if "noteref" not in node.get(EPUB_TYPE, "").split():
            yield node.text or ""
            for child in node:
                yield from parts(child)
        yield node.tail or ""
    return " ".join("".join(parts(element)).split())


def _paragraphs(element):
    for child in element:
        if child.tag == XHTML + "p":
            yield child
        elif child.tag not in (XHTML + "hgroup", XHTML + "header"):
            yield from _paragraphs(child)


def documents(key, path):
    source = SOURCES[key]
    with open(path, "rb") as f:
        data = verified(f.read(), source)
    prefix = f"{source['repo']}-{source['revision']}/src/epub/text/"
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in sorted(archive.getmembers(), key=lambda item: item.name):
            name = member.name.removeprefix(prefix)
            if not member.isfile() or not member.name.startswith(prefix) or "/" in name or not name.endswith(".xhtml"):
                continue
            root = ET.fromstring(archive.extractfile(member).read())
            body = root.find(XHTML + "body")
            kind = body.get(EPUB_TYPE, "").split() if body is not None else []
            if "bodymatter" not in kind or ("z3998:fiction" in kind) != source["fiction"]:
                continue
            title = _text(root.find(XHTML + "head/" + XHTML + "title"))
            url = f"https://github.com/standardebooks/{source['repo']}/blob/{source['revision']}/src/epub/text/{name}"
            paragraphs = [_text(p) for p in _paragraphs(body)]
            paragraphs = [p for p in paragraphs if p]
            if source["fiction"] and paragraphs:
                count += 1
                yield title, url, "\n\n".join(paragraphs)
            elif not source["fiction"]:
                for number, text in enumerate(paragraphs, 1):
                    count += 1
                    yield f"{title} - passage {number}", url, text
    if not count:
        raise ValueError(f"{source['repo']} archive contains no matching narrative text")


if __name__ == "__main__":
    for key in SOURCES:
        print(f"Fetched verified worldbuilding source: {fetch(key)}")
