"""Zip built library folders into release parts and write the manifest the app downloads from.

Usage: python3 packaging/make_packs.py --base-url URL [--part-mb 1900] [--version YYYY-MM-DD] [--notes TEXT] dnd-2024=DIR
  e.g. --base-url https://github.com/owner/repo/releases/download/v1.0.0 dnd-2024=dist/dnd-2024
DIR must hold the D&D 2024 SRD and optionally approved community and worldbuilding sources,
built with LIBRARY_OUT=DIR library/build_library.py --public.
Writes dist/packs/library-<id>.zip.NNN parts and dist/packs/library-packs.json; publish the parts in that release
and the JSON at docs/library-packs.json (the app reads it from the project's web page).
Each zip carries SOURCES.md, since several sources' licenses ask for the license to travel with every copy.
--version (default: today) dates the packs; installed copies of the app offer a pack with a newer date as an update.
--notes says in a sentence what changed, for that offer ("Removes about 2,600 repeated pages, ...").
GitHub release files must be under 2 GB, hence the parts; the app unzips straight from them after downloading,
deleting each part once everything in it is unpacked. install_bytes is the most that puts on the disk at once.
"""
import datetime
import hashlib
import json
import os
import re
import sqlite3
import sys
import zipfile

LABELS = {"dnd-2024": "D&D 2024 SRD: System Reference Document 5.2.1 (CC BY 4.0)"}
COMMUNITY_SHA256 = "ba0defe443b93f4d02bf26ffbc2ff7da0bb9f1ce82bfc4d4784190b0d00bc984"
WORLDBUILDING = {
    "indian-fairy-tales": ("historical folklore",
                           "bb7479704d56ac4b7ea36088ff9ed94e87302f0b63e246ba550c263c45e70e9a",
                           "Joseph Jacobs"),
    "herodotus-histories": ("ancient historical account",
                            "3123580f39ba4bcb62d4ca34e8c743c4978cff68285a32a3ee176993019edca2",
                            "Herodotus"),
    "grimm-household-tales": ("historical folklore",
                             "bace4e77b292668ea3f72e7048fb04053f7fb1e1d7865bb64e67f0e0748a2f73",
                             "Jacob and Wilhelm Grimm"),
    "russian-folktales": ("historical folklore",
                          "c6184ba4dd09189d5c3496a505b59a396da46127c467b8c2e441bc26208adf61",
                          "A. N. Afanasyev"),
    "irish-fairy-tales": ("historical folklore",
                          "00311f86df2aa6e67d7f13318335d796f81e94da42446b662627cb77e28bee02",
                          "James Stephens"),
    "old-indian-legends": ("historical folklore",
                           "aa33d56769d87378355e6c3d2e099ba3432557aec863d7b53df550630ad96763",
                           "Zitkala-Sa"),
    "wood-beyond-the-world": ("historical fantasy fiction",
                              "514b78aea04d001dfb87227673b3928c66d7ad1b919d6639d967b79943f2851b",
                              "William Morris"),
    "princess-and-the-goblin": ("historical fantasy fiction",
                                "6660a9705fb443836a2767aacc6ef78aaa42fae62a0bc62ffc8e333ad226c8fb",
                                "George MacDonald"),
    "wonderful-wizard-of-oz": ("historical fantasy fiction",
                               "f0cef1234dfaea1e1686e35521630ee016a8db7b6679a52f3726b05c9911cacd",
                               "L. Frank Baum"),
}

args = sys.argv[1:]
base_url = args[args.index("--base-url") + 1].rstrip("/")
part_bytes = int(args[args.index("--part-mb") + 1]) * 1_000_000 if "--part-mb" in args else 1_900_000_000
version = args[args.index("--version") + 1] if "--version" in args else datetime.date.today().isoformat()
notes = args[args.index("--notes") + 1] if "--notes" in args else None
values = {args.index(flag) + 1 for flag in ("--base-url", "--part-mb", "--version", "--notes") if flag in args}
packs = [a.split("=", 1) for i, a in enumerate(args) if i not in values and "=" in a and not a.startswith("--")]
if not packs or len(packs) != 1 or packs[0][0] not in LABELS:
    sys.exit("only one verified dnd-2024=DIR pack may be published")
out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist", "packs")


def peak_while_installing(zip_path, part_sizes):
    """The most the app has on disk at once while installing: it unpacks the files in the order they sit in the zip
    and deletes each part once every file in it is unpacked."""
    starts = [sum(part_sizes[:n]) for n in range(len(part_sizes))]
    with zipfile.ZipFile(zip_path) as z:
        members = sorted(z.infolist(), key=lambda m: m.header_offset)
    unpacked, peak = 0, sum(part_sizes)
    for m in members:
        unpacked += m.file_size
        kept = sum(size for start, size in zip(starts, part_sizes) if start + size > m.header_offset)
        peak = max(peak, unpacked + kept)
    return peak


manifest = {"packs": []}
for pack_id, folder in packs:
    index_path = os.path.join(folder, "index.sqlite")
    if not os.path.isfile(index_path):
        sys.exit(f"{folder} has no index.sqlite; build and validate the SRD library before packaging it")
    try:
        db = sqlite3.connect(f"file:{index_path}?mode=ro", uri=True)
        rows = db.execute(
            "SELECT key, done, edition, source_type, license, docs, source_sha256 FROM sources").fetchall()
        passages = db.execute("SELECT COUNT(*) FROM passages").fetchone()[0]
    except sqlite3.OperationalError as exc:
        sys.exit(f"{folder} is not a verified D&D SRD library (missing source metadata): {exc}")
    by_key = {row[0]: row for row in rows}
    srd = by_key.get("dnd-srd-2024")
    community = by_key.get("your5e-monsters")
    if (len(by_key) != len(rows) or set(by_key) - {"dnd-srd-2024", "your5e-monsters", *WORLDBUILDING}
            or not srd or srd[1] != 1 or srd[2] != "SRD 5.2.1" or srd[3] != "official_rules"
            or not isinstance(srd[5], int) or srd[5] < 1 or passages < 1
            or "Wizards of the Coast LLC" not in (srd[4] or "")
            or "creativecommons.org/licenses/by/4.0/" not in (srd[4] or "")
            or not re.fullmatch(r"[a-f0-9]{64}", srd[6] or "")
            or (community and (community[1] != 1 or community[2] != "2024-compatible community content"
                or community[3] != "unofficial" or not isinstance(community[5], int) or community[5] < 1
                or community[6] != COMMUNITY_SHA256 or "your5e.com" not in (community[4] or "")
                or "creativecommons.org/licenses/by/4.0/" not in (community[4] or "")))
            or any(row[1] != 1 or row[2] != edition or row[3] != "worldbuilding"
                   or not isinstance(row[5], int) or row[5] < 1 or row[6] != digest
                   or author not in (row[4] or "") or "Standard Ebooks" not in (row[4] or "")
                   or "creativecommons.org/publicdomain/zero/1.0/" not in (row[4] or "")
                   for key, (edition, digest, author) in WORLDBUILDING.items()
                   if (row := by_key.get(key)))):
        sys.exit(f"{folder} must contain only the completed, attributed SRD 5.2.1 and approved additional sources")
    try:
        indexed_files = {row[0] for row in db.execute("SELECT path FROM files")}
    except sqlite3.OperationalError as exc:
        sys.exit(f"{folder} is missing the library file index: {exc}")
    finally:
        db.close()
    text_dir = os.path.join(folder, "text")
    actual_files = set()
    for root, dirs, files in os.walk(text_dir):
        if any(os.path.islink(os.path.join(root, name)) for name in dirs + files):
            sys.exit(f"{text_dir} must not contain symbolic links")
        actual_files.update(os.path.relpath(os.path.join(root, name), text_dir) for name in files)
    if not indexed_files or actual_files != indexed_files:
        sys.exit(f"{text_dir} must contain exactly the indexed library files; use a fresh library build")
    articles, sources = sum(row[5] for row in rows), len(rows)
    os.makedirs(out_dir, exist_ok=True)
    zip_path = os.path.join(out_dir, f"library-{pack_id}.zip")
    print(f"zipping {pack_id}: {articles:,} articles from {sources} sources", flush=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        z.write(os.path.join(os.path.dirname(out_dir), "..", "SOURCES.md"), "SOURCES.md")
        z.write(os.path.join(folder, "index.sqlite"), "index.sqlite")
        for root, _, files in os.walk(os.path.join(folder, "text")):
            for name in sorted(files):
                full = os.path.join(root, name)
                z.write(full, os.path.relpath(full, folder))
    parts = []
    with open(zip_path, "rb") as f:
        n = 0
        while chunk := f.read(part_bytes):
            name = f"library-{pack_id}.zip.{n:03d}"
            with open(os.path.join(out_dir, name), "wb") as p:
                p.write(chunk)
            parts.append({"url": f"{base_url}/{name}", "bytes": len(chunk),
                          "sha256": hashlib.sha256(chunk).hexdigest()})
            n += 1
    install_bytes = peak_while_installing(zip_path, [p["bytes"] for p in parts])
    os.remove(zip_path)
    gb = sum(p["bytes"] for p in parts) / 1e9
    extras = (["community content"] if community else []) + (
        ["worldbuilding references"] if set(by_key) & WORLDBUILDING.keys() else [])
    label = ("D&D 2024 reference library: SRD 5.2.1 and " + " and ".join(extras)
             if extras else LABELS[pack_id])
    size = f"{gb * 1000:.1f} MB" if gb < 0.1 else f"{gb:.1f} GB"
    manifest["packs"].append({"id": pack_id, "label": f"{label} ({size}, {articles:,} articles)",
                              "gb": gb, "articles": articles, "version": version,
                              "install_bytes": install_bytes, "parts": parts, **({"notes": notes} if notes else {})})
    print(f"  {len(parts)} parts, {gb:.2f} GB", flush=True)

with open(os.path.join(out_dir, "library-packs.json"), "w") as f:
    json.dump(manifest, f, indent=1)
print("wrote", os.path.join(out_dir, "library-packs.json"))
