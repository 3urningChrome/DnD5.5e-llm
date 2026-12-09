"""Fetch pinned public-domain folklore, fantasy, and history as inspiration, not game rules."""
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
    "grimm-household-tales": {
        "repo": "jacob-grimm_wilhelm-grimm_household-tales_margaret-hunt",
        "revision": "82b612de35a3b8886d5cfb86cb4b11c115caa3bf",
        "sha256": "bace4e77b292668ea3f72e7048fb04053f7fb1e1d7865bb64e67f0e0748a2f73",
        "label": "Household Tales (Jacob and Wilhelm Grimm, Hunt translation; folklore, not game rules)",
        "edition": "historical folklore",
        "license": ("Household Tales by Jacob and Wilhelm Grimm, translated by Margaret Hunt, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "russian-folktales": {
        "repo": "a-n-afanasyev_russian-folktales_leonard-a-magnus",
        "revision": "de36d637195f7facb622cbff54410c7064b09a01",
        "sha256": "c6184ba4dd09189d5c3496a505b59a396da46127c467b8c2e441bc26208adf61",
        "label": "Russian Folktales (A. N. Afanasyev, Magnus translation; folklore, not game rules)",
        "edition": "historical folklore",
        "license": ("Russian Folktales by A. N. Afanasyev, translated by Leonard A. Magnus, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "irish-fairy-tales": {
        "repo": "james-stephens_irish-fairy-tales",
        "revision": "17370b722651d590cc8efcd205601de3a4f749ff",
        "sha256": "00311f86df2aa6e67d7f13318335d796f81e94da42446b662627cb77e28bee02",
        "label": "Irish Fairy Tales (James Stephens; folklore, not game rules)",
        "edition": "historical folklore",
        "license": ("Irish Fairy Tales by James Stephens, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "old-indian-legends": {
        "repo": "zitkala-sa_old-indian-legends",
        "revision": "ec16e8dbc01e5d938dd7125ae639c7e289ab545c",
        "sha256": "aa33d56769d87378355e6c3d2e099ba3432557aec863d7b53df550630ad96763",
        "label": "Old Indian Legends (Zitkala-Sa; Dakota stories, not game rules)",
        "edition": "historical folklore",
        "license": ("Old Indian Legends by Zitkala-Sa, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "wood-beyond-the-world": {
        "repo": "william-morris_the-wood-beyond-the-world",
        "revision": "a981891ce48b6c1bc9d1dd113ee75d3105658bdb",
        "sha256": "514b78aea04d001dfb87227673b3928c66d7ad1b919d6639d967b79943f2851b",
        "label": "The Wood Beyond the World (William Morris; fantasy fiction, not game rules)",
        "edition": "historical fantasy fiction",
        "license": ("The Wood Beyond the World by William Morris, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "princess-and-the-goblin": {
        "repo": "george-macdonald_the-princess-and-the-goblin",
        "revision": "e6063570d209c530c4d4c0d81ff7c693a5831129",
        "sha256": "6660a9705fb443836a2767aacc6ef78aaa42fae62a0bc62ffc8e333ad226c8fb",
        "label": "The Princess and the Goblin (George MacDonald; fantasy fiction, not game rules)",
        "edition": "historical fantasy fiction",
        "license": ("The Princess and the Goblin by George MacDonald, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
    },
    "wonderful-wizard-of-oz": {
        "repo": "l-frank-baum_the-wonderful-wizard-of-oz",
        "revision": "d302aeba0373fcef5224c12e36728c477f22fbb8",
        "sha256": "f0cef1234dfaea1e1686e35521630ee016a8db7b6679a52f3726b05c9911cacd",
        "label": "The Wonderful Wizard of Oz (L. Frank Baum; fantasy fiction, not game rules)",
        "edition": "historical fantasy fiction",
        "license": ("The Wonderful Wizard of Oz by L. Frank Baum, Standard Ebooks edition. "
                    "Source text is in the US public domain; Standard Ebooks contributions are CC0 1.0 "
                    "https://creativecommons.org/publicdomain/zero/1.0/. Rights may differ outside the US."),
        "fiction": True,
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
