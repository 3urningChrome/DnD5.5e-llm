"""Checks for two small fixes from the 0.3.0 Windows test (done Oct 28 2026):
a made-up title after a real collection's name must not pass the Sources check,
and a reply that only answers "remember this" or "forget that" gets no "Sources: none (from its own knowledge)" line.
No Ollama: a fake model (core._stream) and a fake library.

Usage: .venv/bin/python tests/sources_fix_test.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


# ---- a made-up title after a collection's name ----
read = [{"title": "Grappled", "source": "SRD"}]
for item, want in [("SRD: Dragon Spell Table", False), ("SRD - Dragon Spell Table", False),
                   ("SRD — Dragon Spell Table", False), ("Dragon Spell Table (SRD)", False),
                   ("SRD", True), ("SRD: Grappled", True), ("Grappled (SRD)", True),
                   ("Grappled: condition effects", True), ("Grappled - movement", True),
                   ("Grappled (Your5e)", False)]:
    check(f"_opened({item!r}) == {want}", core._opened(item, read) == want, core._opened(item, read))

# ---- replies to "remember" and "forget" ----
rounds = []


def fake_stream(model, messages, tools, think, options):
    yield from rounds.pop(0)
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_stream


class Lib:
    has_personal = False

    def labels(self):
        return ["SRD"]

    def search(self, query, topic="any", limit=8):
        return []

    def read(self, pid, max_chars=5000):
        return None


def answer(question, reply):
    rounds[:] = [[{"message": {"content": reply}}]]
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": question}]
    return next(e for e in core.chat_events("nemotron", Lib(), msgs, caps={"tools"}) if e["type"] == "done")["answer"]


got = answer("Please forget where I live.", "Done. I've forgotten where you live.")
check("forget: no Sources line", "Sources" not in got, got)
got = answer("Remember that I prefer concise answers.", "Got it. I'll remember your preference.")
check("remember: no Sources line", "Sources" not in got, got)
got = answer("Remember I prefer brief answers. How does grappling work?",
             "The Grappled condition affects movement and attacks.")
check("remember plus a question: still says it answered from its own knowledge",
      "Sources: none (from its own knowledge)" in got, got)
got = answer("Remember I play a fighter. how does grappling work",
             "Got it. Grappling imposes the Grappled condition.")
check("remember plus a question without a question mark: keeps the line",
      "Sources: none (from its own knowledge)" in got, got)
got = answer("Keep in mind I prefer brief answers. Tell me how advantage works.",
             "Noted. Advantage affects how you roll.")
check("keep in mind plus 'tell me which': keeps the line", "Sources: none (from its own knowledge)" in got, got)
got = answer("Remember that I can't play on Sundays.", "Got it, I’ll remember that you can't play on Sundays.")
check("remember with a curly apostrophe in the reply: no line", "Sources" not in got, got)
got = answer("How does difficult terrain affect movement?", "It costs additional movement.")
check("a plain question answered from memory keeps the line", "Sources: none (from its own knowledge)" in got, got)

print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
