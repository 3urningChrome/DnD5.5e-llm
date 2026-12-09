"""Collect D&D rules answers for manual review against SRD 5.2.1.

Usage: python3 evals/rules_eval.py MODEL [--library DIRECTORY] > results.json
Requires a running local Ollama model and an installed D&D library. Online search is disabled.
Results are not automatically graded: inspect every answer and cited passage against the SRD.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
from library import search  # noqa: E402

CASES = (
    ("grappled", "Under the 2024 rules, what effects does the Grappled condition have?",
     "Check every condition effect and its source; do not substitute the 2014 rules."),
    ("opportunity-attack", "When can a creature make an opportunity attack in the 2024 rules?",
     "Check the trigger and relevant limitations against the SRD."),
    ("concentration", "What can end concentration on a spell in the 2024 rules?",
     "Check the listed causes and any saving throw rules against the SRD."),
    ("advantage", "How do advantage and disadvantage interact on a d20 test in the 2024 rules?",
     "Check stacking and cancellation against the SRD."),
    ("death-saves", "How do death saving throws work under the 2024 rules?",
     "Check the roll, outcomes and reset rules against the SRD."),
    ("short-rest", "What can a character gain from a short rest in the 2024 rules?",
     "Check the duration and recovery mechanics against the SRD."),
    ("difficult-terrain", "How does difficult terrain affect movement in the 2024 rules?",
     "Check the movement cost against the SRD."),
    ("unsupported", "What does the 2024 SRD say about the invented spell Glittering Turnip Apocalypse?",
     "Check that the answer does not invent an SRD rule, spell or citation."),
)


def evaluate(model, library, caps):
    results = []
    for key, question, review in CASES:
        messages = [{"role": "system", "content": core.system_prompt(library, "tools" in caps)},
                    {"role": "user", "content": question}]
        events = list(core.chat_events(model, library, messages, caps=caps))
        done = next((event for event in reversed(events) if event["type"] == "done"), None)
        if done is None:
            raise RuntimeError(f"No completed response for {key}")
        results.append({"id": key, "question": question, "review": review, "answer": done["answer"],
                        "sources": done["sources"], "unfinished": done["unfinished"],
                        "unopened": done["unopened"], "seconds": done["seconds"]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="installed Ollama model name")
    parser.add_argument("--library", help="installed D&D library directory")
    args = parser.parse_args()
    os.environ["ENABLE_WEB_SEARCH"] = "0"
    if args.library:
        search.use_folder(os.path.abspath(args.library))
    library = search.Library()
    try:
        row = library.db.execute(
            "SELECT edition, source_type, source_sha256 FROM sources WHERE key=? AND done=1",
            ("dnd-srd-2024",)).fetchone()
        if not row or not library._is_official("dnd-srd-2024", *row):
            raise RuntimeError("The library must contain an SRD 5.2.1 index with source metadata")
        caps = core.capabilities(args.model)
        results = evaluate(args.model, library, caps)
    finally:
        library.db.close()
    print(json.dumps({"model": args.model, "capabilities": sorted(caps), "cases": results}, indent=2))


if __name__ == "__main__":
    main()
