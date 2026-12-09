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
It also supports historical folklore and an ancient historical account for worldbuilding inspiration.
These are not D&D rules or established campaign facts; their historical perspectives and claims can be
biased or inaccurate. Published packs contain only the sources listed in their catalog and installed index.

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

Online search is a separate, optional source and requires a configured provider. Before a query is sent, the server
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

## Building

On macOS with Xcode command-line tools, `packaging/build.sh` builds the platform packages under `dist/`. The build
includes the application runtime, not licensed D&D rule content. Package names and app identity use DnD Rules
Assistant branding. Automatic package updates are not available; distribute builds manually.

To publish a Windows release, run **Package and publish release** from Actions on `main`. Each manual run increments
the patch version in `packaging/VERSION`, builds both packages, and publishes the Windows package as a GitHub release.
The Mac and Windows packages are also available as a workflow artifact. If publishing fails after the version and tag
are pushed, download the Windows package from that artifact and create a release for the existing tag manually.

## License

Application code: MIT ([LICENSE](LICENSE)). Third-party data and libraries retain their own licenses. Consult each
source's license before importing or sharing it. This assistant can make mistakes; check the underlying sources.
