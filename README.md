# D&D 2024 Rules Assistant

A local-AI assistant interface for questions about the 2024 fifth-edition Dungeons & Dragons rules. The 2024 rules are
a revised ruleset, distinct from the 2014 fifth-edition rules. Tell the assistant which edition you mean and verify
answers against the source you use.

## Rules coverage and sources

The official 2024 rulebooks are **not included**. The redistributable rules source is the 2024
System Reference Document 5.2.1 (SRD), published at
[D&D Beyond's SRD page](https://www.dndbeyond.com/srd) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The SRD is a limited reference, not the complete rulebooks; even when available, it does not provide complete rules
coverage. See [SOURCES.md](SOURCES.md) for source and attribution details. Without a relevant indexed source, an answer
may come from the model's general knowledge and may be incorrect or describe the wrong rules version.

The library build supports unofficial, 2024-style community monsters from your5e.com. These are
alternatives rather than official stat blocks, and have not been independently checked for rules accuracy.
It also supports historical folklore, fantasy fiction and an ancient historical account for worldbuilding inspiration.
These are not D&D rules or established campaign facts; their historical perspectives and claims can be
biased or inaccurate. Published packs contain only the sources listed in their catalog and installed index.
If no library is installed, choose **Install library** to download an available pack or select an existing library folder.

Use **Your files** to import local PDF, Word, EPUB, HTML, Markdown, CSV, or text references that you are entitled to
use. Imported material is indexed on this computer and can be searched with any installed library. Answers can show
passages and sources the model used; inspect the source yourself, check its edition and publication details, and do
not treat a citation as proof that the answer is correct. The app cannot import material you do not provide or fill
gaps in unavailable coverage.

Dungeons & Dragons and related marks are the property of Wizards of the Coast LLC. This independent project is not
affiliated with or endorsed by Wizards of the Coast. Do not redistribute copyrighted rulebook files; follow the
license and terms for every source you import.

## Local AI and online queries

The application uses a locally running model. Model and library setup may require downloads. The UI also supports
importing personal reference files and inspecting retrieved passages.

Online search is a separate, optional source and requires an API key. Without a key, the assistant does not offer
online search or request approval. Tavily is the only supported provider; it uses the key saved in Online search
settings or `TAVILY_API_KEY`. Before a query is sent, the server
emits a `web_approval` request and the UI displays its provider and exact query in an editable prompt. The UI sends
the decision to `/api/web-search/approve`; only an explicit approval sends the query, and cancel denies it. The UI
never auto-approves. If the approval service or provider is unavailable, the search cannot proceed.

## Campaigns and journals

Use **Campaigns** to create local campaigns and keep world entries, house rules and session journals. DM-only records
are excluded from player-view searches, exports and chat context. The view is a spoiler control, not authentication:
anyone with access to this computer can switch views or read the database. Players can edit player-visible session
records; DMs can manage all records.

To turn an AI answer into a draft, select a campaign and view, ask a question, then enter a record title in Campaigns
and choose **Propose last AI answer**. Review and approve it before it becomes canon. Conflicting edits prevent approval
or undo rather than silently overwriting changes. Export a campaign backup and import it as a new campaign.

Campaign chats use visible campaign records and all installed library sources, including unofficial ones. They exclude
global Memory and Your files because those have no campaign visibility labels. Each campaign question starts a fresh
model context; save relevant facts in records for later questions. If the rules pack is unavailable, use a non-campaign
chat with permitted imports for source-backed rules lookup.

In a selected campaign, the assistant updates the campaign on its own when an exchange contains durable facts, such as
events, decisions, characters, places or house rules you state or accept. It skips rules questions, speculation and
anything already recorded. Organic saves are quiet apart from a "Saved campaign note" line below the answer. You can
also ask it explicitly to save a fact or update the campaign, or to save part of its preceding answer. Notes are new
session records with generated titles; DM-view notes are DM-only and player-view notes are player-visible. This costs one
extra model call per campaign answer, with one retry if its response is incomplete or invalid JSON. If saving still
fails, add the note manually in **Campaigns**. Check and edit saved records there. This is separate from the global
Memory setting.

In **Campaigns**, choose **Suggest tidy notes** to have the selected model propose merges of related records.
Review the original and consolidated text, select the suggestions you want, and apply them. Review AI output for lost
or incorrect details; nothing changes until you apply it. Merges keep type, visibility and origin separate. Players
can tidy only player-visible session records. Records with additional structured data or oversized notes are skipped,
and large collections are processed in batches, so related notes in different batches may not be merged. Applied
updates and deletions appear under **Proposed changes** and can be undone individually unless subsequently edited.
Export a DM backup before tidying if you want a complete restore point.

## Building

The supported release target is Windows 10/11 (64-bit). On Linux, run `bash packaging/build-windows.sh` to build the
Windows package under `dist/`; the build requires Python 3 with pip, curl, tar and zip, and internet access, but no
Ollama model. It includes the application runtime, not licensed D&D rule content. Installed copies check `docs/update.json`
on this repository once a day and offer verified (size and SHA-256) Windows updates; the release workflow publishes it.
Use **Updates** to check manually or install an available update; installation restarts the assistant.
Updates retain your settings and chosen library and Your files locations. If one of these folders is inside a folder
the updater replaces, move it outside the app and update folders before updating to keep its contents safe.

To publish a release, run **Package and publish release** from Actions on `main`. Each manual run increments
the patch version in `packaging/VERSION`, runs the tests, builds the Windows package, and publishes it as a GitHub release.
The package is also available as a workflow artifact. If publishing fails after the version and tag are pushed,
download the package from that artifact and create a release for the existing tag manually.

Run `python3 tests/run_all.py` to run the test suite. Library indexing tests require SQLite 3.43 or newer with FTS5.
Development overrides use `DND_LLM_APP_DIR`, `DND_LLM_FILES`, and `DND_LLM_LIBRARY`; update any existing scripts
that used the previous product's environment variable names.

For a small D&D-specific model evaluation, run `python3 evals/rules_eval.py MODEL > results.json` with Ollama and
the SRD library installed. Review each answer and citation against SRD 5.2.1; the script collects evidence but does
not automatically grade accuracy or establish a release threshold.

## License

Application code: MIT ([LICENSE](LICENSE)). Third-party data and libraries retain their own licenses. Consult each
source's license before importing or sharing it. This assistant can make mistakes; check the underlying sources.
