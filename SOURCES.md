# Library sources and licenses

The current redistributable rules library is limited to the official D&D 2024 System Reference
Document (SRD 5.2.1). Its PDF is fetched from the official D&D Beyond SRD page by
`library/fetch_dnd_srd.py`; the fetcher verifies the edition, records the source URL and SHA-256,
and writes the required attribution and license into its manifest. `library/build_library.py`
validates that manifest before indexing the text. No proprietary rulebooks or other D&D source
books are included.

The SRD is provided by Wizards of the Coast LLC under the Creative Commons Attribution 4.0
International License (CC BY 4.0): https://creativecommons.org/licenses/by/4.0/. Required
attribution, retained with the indexed source:

> This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by
> Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd.

The source uses the 2024 rules edition, version SRD 5.2.1. The source's official publication and
license are documented at [D&D Beyond's SRD page](https://www.dndbeyond.com/srd). A build can be
reproduced with:

```sh
python3 library/fetch_dnd_srd.py
LIBRARY_OUT=dist/dnd-2024 python3 library/build_library.py --public --only dnd-srd-2024
python3 packaging/make_packs.py --base-url RELEASE_URL dnd-2024=dist/dnd-2024
```

`docs/library-packs.json` intentionally contains no offers until a verified SRD pack is built and
published. Existing survival-oriented libraries/packs are not advertised or eligible for this
packaging path.

## D&D sources for future evaluation

The sources below are candidates, **not included or approved for publication**. Check the exact
content, edition, redistribution terms, required notices and extraction quality before adding
them. Free online access is not necessarily permission to redistribute.

| Source | Potential coverage | License and limitations | Possible use |
|---|---|---|---|
| [D&D 2014 SRD 5.1](https://www.dndbeyond.com/srd) | Older fifth-edition rules, spells and monsters | CC BY 4.0 with its own attribution; rules differ from 2024 | Optional, separately labeled 2014 pack; never silently mix into 2024 answers |
| [Open5e Originals](https://open5e.com/sources/open5e-2024) | Community-created items | Listed by Open5e under OGL 1.0a; review the actual open content, required notices and edition compatibility | Optional third-party content, distinguished from official rules |
| [Tome of Beasts](https://open5e.com/sources/tob) | Kobold Press fifth-edition monsters | Listed by Open5e under OGL 1.0a; verify open-content boundaries, required notices and compatibility with 2024 rules | Optional third-party bestiary |
| [Deep Magic](https://open5e.com/sources/deepm) | Kobold Press fifth-edition spells | Listed by Open5e under OGL 1.0a; verify open-content boundaries, required notices and compatibility with 2024 rules | Optional third-party spell reference |
| [5th Edition Monsters](https://github.com/your5e/monsters) | Community-created fifth-edition monster material | Publisher states CC BY 4.0 with attribution; check source contents and edition compatibility | Optional third-party bestiary |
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

D&D Beyond Basic Rules, commercial D&D rulebooks, adventures and settings are not included. Wizards
distinguishes its [Basic Rules from the CC-licensed SRD](https://www.dndbeyond.com/posts/1949-you-can-now-publish-your-own-creations-using-the).
Do not redistribute them merely because they can be read online or purchased. People can import
their own permitted references through **Your files**, which is local and separate from published packs.

Legacy personal-build adapters remain in the code but are not part of the D&D pack. Consult the
[original project's source catalog](https://github.com/3urningChrome/survival-llm-Internet-enabled/blob/main/SOURCES.md)
for their historical licensing and exclusions before using them.
