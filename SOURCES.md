# Library sources and licenses

The official rules source is the D&D 2024 System Reference Document
(SRD 5.2.1). `library/fetch_dnd_srd.py` can fetch the PDF from the official D&D Beyond SRD page
or, with `--mirror`, from a pinned Open5e copy. It verifies the edition, records the actual
download URL and SHA-256, and writes the required attribution and license into its manifest.
`library/build_library.py` validates that manifest and the PDF checksum before indexing each nonempty PDF page separately.
Search results identify the PDF page, not necessarily a rules section. No proprietary rulebooks are included.

The public library build can also include **5th Edition Monsters**, unofficial community content by
[your5e.com](https://github.com/your5e/monsters). Its publisher describes the 2024 SRD as its baseline,
with inspiration from earlier and other systems; the project is unfinished and individual entries have
not been independently checked against official rules. Treat the monsters as alternatives, not official
stat blocks. The build uses text only, strips Obsidian links, and excludes the one record without
2024-style initiative. The pinned revision is `3af75e7ead7b619ead007f9beca1ce12f627432c`;
its downloaded archive SHA-256 is `ba0defe443b93f4d02bf26ffbc2ff7da0bb9f1ce82bfc4d4784190b0d00bc984`.

This work includes material from 5th Edition Monsters by your5e.com (text additions by Mark Norman
Francis), available at https://github.com/your5e/monsters, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It includes material from SRD 5.2.1
by Wizards of the Coast LLC, with the attribution below. The local index normalizes links and omits
images. Campaign chats can search the community content as well as the official SRD.

The build also supports historical folklore, fantasy fiction and an ancient account as
**worldbuilding inspiration**, not D&D rules or campaign canon. These older texts contain dated
cultural perspectives and should not be treated as authoritative accounts of present-day cultures
or reliable modern history. Respect living cultural traditions when using folklore:

* [Indian Fairy Tales](https://standardebooks.org/ebooks/joseph-jacobs/indian-fairy-tales), collected
  by Joseph Jacobs (1892): 29 stories of folklore and fantasy. Pinned Standard Ebooks repository
  revision `8c10f7580ef7d94217afb98acde3212af56d406c`, archive SHA-256
  `bb7479704d56ac4b7ea36088ff9ed94e87302f0b63e246ba550c263c45e70e9a`.
* [Histories](https://standardebooks.org/ebooks/herodotus/histories/g-c-macaulay), by Herodotus,
  translated by G. C. Macaulay (1904): an ancient account of peoples, places and events, with
  inaccuracies and the author's biases. Pinned Standard Ebooks repository revision
  `ace49670eda4360bc5b5fb0d4646a9c3830ed341`, archive SHA-256
  `3123580f39ba4bcb62d4ca34e8c743c4978cff68285a32a3ee176993019edca2`.
* [Household Tales](https://standardebooks.org/ebooks/jacob-grimm_wilhelm-grimm/household-tales/margaret-hunt),
  collected by Jacob and Wilhelm Grimm and translated by Margaret Hunt: German fairy tales.
  Repository revision `82b612de35a3b8886d5cfb86cb4b11c115caa3bf`, archive SHA-256
  `bace4e77b292668ea3f72e7048fb04053f7fb1e1d7865bb64e67f0e0748a2f73`.
* [Russian Folktales](https://standardebooks.org/ebooks/a-n-afanasyev/russian-folktales/leonard-a-magnus),
  collected by A. N. Afanasyev and translated by Leonard A. Magnus: Russian folklore.
  Repository revision `de36d637195f7facb622cbff54410c7064b09a01`, archive SHA-256
  `c6184ba4dd09189d5c3496a505b59a396da46127c467b8c2e441bc26208adf61`.
* [Irish Fairy Tales](https://standardebooks.org/ebooks/james-stephens/irish-fairy-tales), by
  James Stephens: literary retellings of Irish legends. Repository revision
  `17370b722651d590cc8efcd205601de3a4f749ff`, archive SHA-256
  `00311f86df2aa6e67d7f13318335d796f81e94da42446b662627cb77e28bee02`.
* [Old Indian Legends](https://standardebooks.org/ebooks/zitkala-sa/old-indian-legends), by
  Zitkála-Šá: Dakota stories retold by a Dakota author. Repository revision
  `ec16e8dbc01e5d938dd7125ae639c7e289ab545c`, archive SHA-256
  `aa33d56769d87378355e6c3d2e099ba3432557aec863d7b53df550630ad96763`.
* [The Wood Beyond the World](https://standardebooks.org/ebooks/william-morris/the-wood-beyond-the-world),
  by William Morris: a fantasy journey through an imagined land. Repository revision
  `a981891ce48b6c1bc9d1dd113ee75d3105658bdb`, archive SHA-256
  `514b78aea04d001dfb87227673b3928c66d7ad1b919d6639d967b79943f2851b`.
* [The Princess and the Goblin](https://standardebooks.org/ebooks/george-macdonald/the-princess-and-the-goblin),
  by George MacDonald: a fantasy of goblins, mountains and an underground kingdom. Repository
  revision `e6063570d209c530c4d4c0d81ff7c693a5831129`, archive SHA-256
  `6660a9705fb443836a2767aacc6ef78aaa42fae62a0bc62ffc8e333ad226c8fb`.
* [The Wonderful Wizard of Oz](https://standardebooks.org/ebooks/l-frank-baum/the-wonderful-wizard-of-oz),
  by L. Frank Baum: a fantasy journey through Oz. Repository revision
  `d302aeba0373fcef5224c12e36728c477f22fbb8`, archive SHA-256
  `f0cef1234dfaea1e1686e35521630ee016a8db7b6679a52f3726b05c9911cacd`.

The original works are in the US public domain; Standard Ebooks dedicates its own contributions to
the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Rights may
differ outside the US. The build extracts narrative text only, not artwork, notes, or front matter.
The installed index identifies these as `worldbuilding`; campaign chats can search them too.

The SRD is provided by Wizards of the Coast LLC under the Creative Commons Attribution 4.0
International License (CC BY 4.0): https://creativecommons.org/licenses/by/4.0/. Required
attribution, retained with the indexed source:

> This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by
> Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed
> under the Creative Commons Attribution 4.0 International License, available at
> https://creativecommons.org/licenses/by/4.0/legalcode.

The source uses the 2024 rules edition, version SRD 5.2.1. The source's official publication and
license are documented at [D&D Beyond's SRD page](https://www.dndbeyond.com/srd). A build can be
reproduced with:

```sh
python3 library/fetch_dnd_srd.py --mirror
python3 library/community_monsters.py
python3 library/worldbuilding_sources.py
LIBRARY_OUT=dist/dnd-2024 python3 library/build_library.py --public
python3 packaging/make_packs.py --base-url RELEASE_URL dnd-2024=dist/dnd-2024
```

The mirror is pinned to Open5e commit `766b8764989c6597de6afbba5b894b6630cb5d39` and PDF
SHA-256 `8974902d109d6e63672d7c490bde9ccf052410503d9cfa768237154fbc5e3d87`. Open5e
identifies it as the PDF from D&D Beyond; matching a second mirror and the stated edition does
not independently authenticate it against the official download.

The build requires Poppler's `pdftotext` and an SQLite version supporting FTS5
`contentless_delete`. Use a fresh `LIBRARY_OUT` when building a release: an existing completed
index with the same PDF checksum is not automatically rebuilt after changes to the indexing code.

The **Publish SRD library** workflow is manually run on `main` with a newer `YYYY-MM-DD` version.
It builds the pinned mirror, publishes a separate `library-YYYY-MM-DD` release without changing the
latest app release, and commits the pack catalog only after publication. If the catalog push fails,
the release exists but is not advertised; an administrator can check the release and copy its
`library-packs.json` asset into `docs/library-packs.json`.

## D&D sources for future evaluation

The sources below are candidates, **not included or approved for publication**. Check the exact
content, edition, redistribution terms, required notices and extraction quality before adding
them. Free online access is not necessarily permission to redistribute.

| Source | Potential coverage | License and limitations | Possible use |
|---|---|---|---|
| [D&D 2014 SRD 5.1](https://www.dndbeyond.com/srd) | Older fifth-edition rules, spells and monsters | CC BY 4.0 with its own attribution; rules differ from 2024 | Optional, separately labeled 2014 pack; never silently mix into 2024 answers |
| [Open5e Originals](https://open5e.com/sources/open5e-2024) | Community-created items | Listed by Open5e under OGL 1.0a; review the actual open content, required notices and edition compatibility | Optional third-party content, distinguished from official rules |
| [Tome of Beasts](https://open5e.com/sources/tob) | Kobold Press fifth-edition monsters | Listed by Open5e under OGL 1.0a; verify open-content boundaries, required notices and compatibility with 2024 rules | Optional third-party bestiary |
| [Tome of Beasts 2](https://open5e.com/sources/tob2) and [3](https://open5e.com/sources/tob3) | Additional Kobold Press monsters | Open5e labels these as 2014 fifth edition and OGL 1.0a; review open-content boundaries and notices | Optional, separately labeled third-party bestiaries |
| [Creature Codex](https://open5e.com/sources/ccdx) | More Kobold Press monsters | Open5e labels it as 2014 fifth edition and OGL 1.0a; review open-content boundaries and notices | Optional third-party bestiary |
| [Deep Magic](https://open5e.com/sources/deepm) | Kobold Press fifth-edition spells | Listed by Open5e under OGL 1.0a; verify open-content boundaries, required notices and compatibility with 2024 rules | Optional third-party spell reference |
| [Deep Magic Extended](https://github.com/open5e/open5e-api/tree/staging/data/v2/kobold-press/deepmx) | Additional Kobold Press spell material | Open5e labels it as 2014 fifth edition and OGL 1.0a; verify its scope, open-content boundaries and notices | Optional third-party spell reference |
| [Role-playing Games Stack Exchange](https://rpg.stackexchange.com/) | Community rules interpretations and DM advice, including 2024 questions | User contributions use CC BY-SA 2.5, 3.0 or 4.0 by contribution date; attribute each question and answer, retain links and review quoted third-party material | Optional community-reference pack; filter by edition and never present answers as official rules |
| [Black Flag Reference Document](https://koboldpress.com/black-flag-roleplaying/) | Kobold Press's open fifth-edition-based game rules | Publisher offers ORC and CC BY 4.0 reference documents; check the chosen document and its notices | Optional separate game-system pack, not a source of official D&D 2024 rules |

The [Stack Exchange licensing guide](https://meta.stackexchange.com/help/licensing) and
[attribution guidance](https://meta.stackexchange.com/questions/396345/i-want-to-use-content-from-a-stack-overflow-stack-exchange-question-and-answer)
describe licensing and per-post attribution. Verify a suitable offline dump and its terms before use;
do not assume every page or quotation can be redistributed.

[Open5e's 2024 SRD](https://open5e.com/sources/srd-2024) is another presentation of the SRD,
not an additional official source. It may help investigate structured data, but its extraction,
completeness and provenance must be checked against the official SRD. Open5e also aggregates
third-party works with different licenses; it is not blanket permission to redistribute every source.

## Accessible files and conversion candidates

The following GitHub files were accessible when checked. Except for the pinned PDF described
above, they are not imported or approved for a pack; accessibility does not establish accuracy.

| Files | What is available | Qualification |
|---|---|---|
| [Open5e SRD source files](https://github.com/open5e/open5e-api/tree/staging/data/raw_sources/srd_5_2) | A 5.2.1 PDF mirror and historical conversion files | The pinned PDF is used for the library as described above. Open5e warns its historical Markdown is incomplete and does not match either PDF; that Markdown is not used. |
| [Open5e 2024 structured SRD](https://github.com/open5e/open5e-api/tree/staging/data/v2/wizards-of-the-coast/srd-2024) | JSON for rules, spells, creatures, classes and equipment | Community-maintained conversion labeled CC BY 4.0; check completeness and accuracy against the official 5.2.1 PDF and preserve attribution. |
| [omni-5e SRD 5.2.1 Markdown](https://github.com/azemoning/omni-5e/tree/main/data/raw/5.2.1) | Chapter-level Markdown covering rules and game content | The repository claims SRD 5.2.1 and CC BY 4.0; its completeness, accuracy and provenance have not been independently verified. |
| [Open5e publisher datasets](https://github.com/open5e/open5e-api/tree/staging/data/v2/kobold-press) | Structured files for Tome of Beasts, Creature Codex and Deep Magic datasets | The examined datasets are labeled 2014/OGL 1.0a. Review each document's terms and content before any reuse. |

[adkinn/srd-5.2.1](https://github.com/adkinn/srd-5.2.1) claims to contain 2024 SRD data, but
its Grappled condition omits the 2024 attack and movement effects shown in Open5e's 2024
conversion. Treat the edition and attribution claims as unverified and do not use this dataset
until its source and contents have been audited against the official PDF.

D&D Beyond Basic Rules, commercial D&D rulebooks, adventures and settings are not included. Wizards
distinguishes its [Basic Rules from the CC-licensed SRD](https://www.dndbeyond.com/posts/1949-you-can-now-publish-your-own-creations-using-the).
Do not redistribute them merely because they can be read online or purchased. People can import
their own permitted references through **Your files**, which is local and separate from published packs.
