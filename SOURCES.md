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

The catalog below describes other source adapters retained for personal, non-package builds.
Their presence here does not make them part of the D&D rules pack; the release packager rejects
every source other than the audited SRD. For the actual terms and exclusions of those historical
personal-library sources, see the records below.

## Retained source adapters (personal builds only; not published pack content)

| Source | What it covers | License | Historical personal build | Where it comes from |
|---|---|---|---|---|
| D&D 2024 System Reference Document 5.2.1 | Rules content from the 2024 edition | CC BY 4.0, Wizards of the Coast LLC; required attribution above | D&D 2024 rules pack only | Official D&D Beyond SRD page; fetched by `library/fetch_dnd_srd.py` |
| Wikipedia, about 930,000 of the most-read articles | General knowledge | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), Wikipedia contributors | Personal builds only | Kiwix `wikipedia_en_top1m` |
| WikiMed | Medical encyclopedia (Wikipedia medicine) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), Wikipedia contributors | Both | Kiwix `wikipedia_en_medicine` |
| WikEM | Emergency medicine | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), WikEM contributors | Both | Kiwix `wikem_en_all` |
| MedlinePlus (NLM-written pages only) | Health topics, lab tests, genetics | Public domain (U.S. National Library of Medicine) | Both | Kiwix `medlineplus.gov_en_all`; licensed sections removed (see below) |
| UK Medicines A to Z | How to take common medicines safely | Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). A static copy of the nhs.uk medicines pages as of September 2026; under the NHS website's terms it is not presented as the NHS website. | Both | Kiwix `nhs.uk_en_medicines` |
| CDC Travelers' Health | Disease, water and food safety | Public domain (CDC). Includes the online CDC Yellow Book; its printed edition is published by Oxford University Press. | Both | Kiwix `wwwnc.cdc.gov_en_all` |
| Ready.gov (FEMA) | Emergency preparedness by hazard | Public domain (FEMA) | Both | Kiwix `ready.gov_en_all` |
| Military medicine manuals | Hospital Corpsman, First Aid (FM 4-25.11), Ship's Medicine Chest, field sanitation, preventive medicine, radiation protection | Public domain (U.S. government). Three volumes that reprint copyrighted material (Military Dermatology, War Psychiatry, FM 21-11) are left out. | Both | Kiwix `irp.fas.org_en_military-medicine` |
| U.S. government survival and first-aid manuals | USAF AFH 10-644 SERE Operations, Army ATP 3-50.21 Survival, ATP 4-02.11 First Aid (2026), TC 21-3 Cold Weather, ATP 4-25.12 Field Sanitation, TB MED 577 Field Water, TB MED 507 Heat, FEMA Are You Ready?, FEMA CERT manual, Joint Trauma System Prolonged Casualty Care | Public domain (17 U.S.C. 105) | Both | `library/fetch_manuals.py` |
| Nuclear War Survival Skills (Cresson Kearny, ORNL, 1979; 1987 edition) | Fallout shelter, water, ventilation | Oak Ridge National Laboratory report; the 1986 additions are copyright Cresson H. Kearny, reproduced with his notice, which is kept in the text | Both | `library/fetch_manuals.py` |
| Emergency Response Guidebook 2024 | Hazardous materials spills and fires | Reproduction permitted without further permission by the participating governments (U.S. DOT/PHMSA, Transport Canada, Mexico's SICT, Argentina's CIQUIME); not for resale | Both | `library/fetch_manuals.py` (from the Internet Archive; the official site refuses scripted downloads) |
| Risk and micromort references | Estimating risks of death: the Social Security life table (2023) restated in micromorts per year and per day, CDC's "Mortality in the United States, 2024" and "Deaths: Leading Causes for 2024", NHTSA's 2024 crash overview (deaths per mile driven), the National Weather Service's lightning odds; plus, in Essentials only, Wikipedia's articles on micromorts, Fermi estimates, life tables, relative risk and related topics | Government statistics: public domain (SSA, CDC, NHTSA, NWS). Wikipedia articles: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Both | `library/fetch_risk.py` (CDC and SSA files from the Internet Archive; their sites refuse scripted downloads) |
| USDA Complete Guide to Home Canning (2015) | Safe canning, botulism prevention | Public domain (USDA) | Both | Kiwix `usda-2015_en` |
| wikiHow (2018 text dump) | How-to guides | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/) (non-commercial), wikiHow contributors | Both | Hugging Face `Lajvi/wikihowAll` (Koupaee and Wang, 2018) |
| iFixit | Repair guides, with each guide's author | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/) (non-commercial) | Everything | Kiwix `ifixit_en_all` |
| Appropedia | Appropriate technology, sustainability | [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/) 3.0 or 4.0 (per page) | Both | Kiwix `appropedia_en_all` |
| Energypedia | Solar, batteries, cookstoves, biogas | [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/) 3.0 or 4.0 (per page) | Both | Kiwix `energypedia_en_all` |
| WikiCiv | Rebuilding technology from scratch | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Both | Kiwix `wikiciv_en_all` |
| Stack Exchange: Home Improvement, The Great Outdoors, Seasoned Advice (cooking), Gardening, Lifehacks, Sustainable Living, Amateur Radio, Medical Sciences, Motor Vehicle Repair, Pets | Practical Q&A, with each post's author | CC BY-SA 2.5, 3.0 or 4.0 by post date ([Stack Exchange licensing](https://stackoverflow.com/help/licensing)) | Both | Kiwix Stack Exchange ZIMs |
| IFRC International First Aid, Resuscitation and Education Guidelines 2020 | Evidence-based first aid | © IFRC; copying allowed for non-commercial use with acknowledgement | Both | `library/fetch_manuals.py` |
| WHO-ICRC Basic Emergency Care; WHO Managing Complications in Pregnancy and Childbirth; WHO Guidelines for Drinking-water Quality | Emergency care, childbirth, safe water | [CC BY-NC-SA 3.0 IGO](https://creativecommons.org/licenses/by-nc-sa/3.0/igo/) (non-commercial). WHO does not endorse this app. | Both | `library/fetch_manuals.py` |

Non-commercial sources (wikiHow, iFixit, IFRC, WHO) are fine for this free project. Anyone who
wants to use the library commercially should rebuild it without them.

## Left out on purpose

- MedlinePlus sections licensed to NLM by third parties: the A.D.A.M. Medical Encyclopedia
  (`/ency/`), ASHP drug information (`/druginfo/meds/`) and Natural Medicines (`/druginfo/natural/`).
  They may occur in default personal builds; `--public` and `--lite` include only the D&D SRD.
- Kiwix "zimgit" collections (post-disaster, water, food, medicine, knots): they bundle PDFs from
  many publishers with mixed rights. Personal builds only, until each document is checked.
- Military Dermatology and War Psychiatry (Textbook of Military Medicine) and FM 21-11 (1988): they reprint
  copyrighted figures and text. FM 4-25.11, which replaced FM 21-11, is included.
- Hesperian books (*Where There Is No Doctor* and others): digital use needs written permission.
- MSF clinical guidelines, the Sphere Handbook, the USAMRIID Blue Book, Red Cross manuals and
  commercial survival books: all rights reserved.
