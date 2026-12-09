"""Fetch and read the pinned, CC BY 4.0 your5e community monster collection."""
import hashlib
import io
import os
import re
import tarfile
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

REVISION = "3af75e7ead7b619ead007f9beca1ce12f627432c"
URL = f"https://codeload.github.com/your5e/monsters/tar.gz/{REVISION}"
SHA256 = "ba0defe443b93f4d02bf26ffbc2ff7da0bb9f1ce82bfc4d4784190b0d00bc984"
SOURCE = "https://github.com/your5e/monsters"
KEY = "your5e-monsters"
LABEL = "5th Edition Monsters (your5e, unofficial community content)"
LICENSE = ("This work includes material from 5th Edition Monsters by your5e.com, "
           "available at https://github.com/your5e/monsters, licensed under the Creative Commons "
           "Attribution 4.0 International License, https://creativecommons.org/licenses/by/4.0/. "
           "Text additions by Mark Norman Francis. Obsidian links and image references were normalized or removed. "
           "This work includes material from the System Reference Document 5.2.1 (SRD 5.2.1) by "
           "Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed "
           "under the Creative Commons Attribution 4.0 International License, available at "
           "https://creativecommons.org/licenses/by/4.0/legalcode.")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "library.noindex", "raw")
FILENAME = "your5e-monsters.tar.gz"


def verified(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("your5e monsters archive checksum mismatch")
    return data


def fetch():
    os.makedirs(ROOT, exist_ok=True)
    path = os.path.join(ROOT, FILENAME)
    if os.path.exists(path):
        with open(path, "rb") as f:
            verified(f.read())
        return path
    with urlopen(URL, timeout=120) as response:
        data = verified(response.read())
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


def documents(path):
    with open(path, "rb") as f:
        data = verified(f.read())
    count = 0
    prefix = f"monsters-{REVISION}/Monsters/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in sorted(archive.getmembers(), key=lambda item: item.name):
            name = member.name.removeprefix(prefix)
            if not member.isfile() or not member.name.startswith(prefix) or "/" in name or not name.endswith(".md"):
                continue
            text = archive.extractfile(member).read().decode("utf-8")
            # Exclude records without the 2024-style initiative field.
            if not re.search(r"^\s*-\s+\*\*Initiative\*\*", text, re.MULTILINE):
                continue
            text = re.sub(r"!\[\[[^\]]+\]\]", "", text)
            text = re.sub(r"\[\[([^]|]+)(?:\|([^]]+))?\]\]", lambda m: m.group(2) or m.group(1), text)
            title = name[:-3]
            count += 1
            yield title, f"{SOURCE}/blob/{REVISION}/Monsters/{quote(name)}", text
    if not count:
        raise ValueError("your5e monsters archive contains no 2024-style monster records")


if __name__ == "__main__":
    print(f"Fetched verified community monsters: {fetch()}")
