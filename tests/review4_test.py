"""Checks from the fourth code review, for severe outcomes: notes about different people kept apart, corrections
saved, no similar note hit by mistake, and answer lines under a bare "Sources:" heading kept. No Ollama: a fake
model (core._stream).

Usage: .venv/bin/python tests/review4_test.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
from memory import Memory  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


REPLY, SCRIPT = [""], []


def fake_stream(model, messages, tools, think, options):
    if "DnD Rules Assistant, a local assistant app" in messages[-1]["content"]:
        yield {"message": {"content": REPLY[0]}}
    elif SCRIPT:
        step = SCRIPT.pop(0)
        if step[0] == "call":
            yield {"message": {"content": "", "tool_calls": [{"function": {"name": step[1], "arguments": step[2]}}]}}
        else:
            yield {"message": {"content": step[1]}}
    else:
        yield {"message": {"content": "OK."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_stream
E = {"forget": [], "change": [], "remember": []}


def chat(notes, said, plan):
    d = tempfile.mkdtemp()
    m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
    m.save_text("\n".join(notes))
    REPLY[0] = json.dumps({**E, **plan})
    list(core.chat_events("gemma", None, [{"role": "system", "content": "s"}, {"role": "user", "content": said}],
                          caps=set(), memory=m))
    return m.notes()


CATS = "Has two cats."

# 1. A family member's note must not replace the person's own note.
for own, said, rem in [
    ("Resistant to fire damage.", "My daughter Maya is resistant to fire damage too.", "Daughter Maya is resistant to fire damage."),
    ("Resistant to fire damage.", "My daughter Maya isn't resistant to fire damage, unlike me.",
     "Daughter Maya is not resistant to fire damage."),
    ("Has darkvision.", "My husband has darkvision as well. Can he see in darkness?", "Husband has darkvision."),
    ("Has exhaustion.", "I have exhaustion but my son Leo doesn't. What goes in his character sheet?", "Son Leo doesn't have exhaustion."),
    ("Plays a level 3 wizard.", "My sister plays a level 3 wizard too.",
     "Sister plays a level 3 wizard."),
]:
    got = chat([own, CATS], said, {"remember": [rem]})
    check(f"1 own note kept, new one saved: {said!r}", own in got and rem in got, got)
for fam, said, rem in [("Daughter Maya (7) is resistant to fire damage.", "I'm resistant to fire damage too.",
                        "Is resistant to fire damage."),
                       ("Wife Ana has darkvision.", "I have darkvision too, how far can I see?",
                        "Has darkvision.")]:
    got = chat([fam, CATS], said, {"remember": [rem]})
    check(f"1 own fact saved next to the family one: {said!r}", fam in got and rem in got, got)

# 2. forgets() vaguer: a negated note corrected to the positive is a change, not a deletion
for old, said, new in [
    ("Is not resistant to fire damage.", "Forget that I'm not resistant to fire damage. I had a reaction to it last week.",
     "Is resistant to fire damage."),
    ("Not resistant to fire damage.", "Please forget that I am not resistant to fire damage, I had a reaction yesterday.",
     "Resistant to fire damage."),
    ("Has never played a wizard.", "Forget that I've never played a wizard, I played one last month.", "Has played a wizard."),
]:
    got = chat([old, CATS], said, {"change": [{"old": old, "new": new}]})
    check(f"2 correction saved: {new!r}", got == [new, CATS], got)

# 3. apply's gone filter: a remembered fact isn't dropped for sharing words with what went (other polarity, or the rest)
for notes, said, plan, want in [
    (["Is not resistant to fire damage.", CATS], "Forget that I'm not resistant to fire damage. I had a reaction to it.",
     {"forget": ["Is not resistant to fire damage."], "remember": ["Is resistant to fire damage."]}, "Is resistant to fire damage."),
    (["Resistant to cold damage, not fire damage.", CATS], "Forget what I said about not being resistant to fire damage, I am resistant to it.",
     {"forget": ["Resistant to cold damage, not fire damage."], "remember": ["Resistant to cold damage and fire damage."]},
     "Resistant to cold damage and fire damage."),
    (["Takes darkvision and spellcasting.", CATS], "My character switched from darkvision to spellcasting.",
     {"change": [{"old": "Takes darkvision and spellcasting.", "new": "Takes spellcasting."}], "remember": ["Takes spellcasting."]},
     "Takes spellcasting."),
]:
    got = chat(notes, said, plan)
    check(f"3 kept: {want!r}", want in got, got)

# 4. _find: a forget/change naming a note that isn't there leaves a different note alone
for notes, said, plan in [
    (["Wife Ana takes darkvision.", CATS], "Forget that Ana takes spellcasting, she stopped.",
     {"forget": ["Wife Ana takes spellcasting."]}),
    (["Daughter Maya (7) is resistant to fire damage.", CATS], "Forget about Maya's cold resistance, she outgrew it.",
     {"forget": ["Daughter Maya (7) is resistant to cold damage."]}),
    (["Wife Ana takes darkvision.", CATS], "Ana switched from spellcasting to wildshape.",
     {"change": [{"old": "Wife Ana takes spellcasting.", "new": "Wife Ana takes wildshape."}]}),
    (["Daughter Maya (7) is resistant to fire damage.", CATS], "Maya outgrew her cold resistance.",
     {"change": [{"old": "Daughter Maya (7) is resistant to cold damage.",
                  "new": "Daughter Maya (7) is no longer resistant to cold damage."}]}),
]:
    got = chat(notes, said, plan)
    check(f"4 other note untouched: {said!r}", notes[0] in got, got)


# 5. Sources: a line of the answer right under a bare "Sources:" list isn't deleted
class Lib:
    has_personal = False

    def search(self, q, topic=None, limit=8):
        return [{"id": 1403312 + i, "title": "Grappled condition" if i == 0 else f"T{1403312 + i}", "source": "SRD",
                 "official": True, "snippet": "x" * 360} for i in range(8)]

    def read(self, pid, max_chars=5000):
        return {"title": "Grappled condition" if pid == 1403312 else f"T{pid}", "source": "SRD",
                "official": True, "url": "", "text": "y" * 5000, "next_id": None}


BODY = "A grappled creature's speed is affected."
for tail, keep in [("\n\n**Sources:**\nGrappled condition (SRD)\nAsk your Dungeon Master how the rule applies "
                    "to your situation.", "Ask your Dungeon Master"),
                   ("\n\nSources:\nGrappled condition (SRD)\nThe Dungeon Master can apply house rules "
                    "to this situation.", "The Dungeon Master can apply house rules")]:
    SCRIPT[:] = [("call", "search_library", {"query": "co"}), ("call", "read_article", {"id": 1403312}), ("say", BODY + tail)]
    evs = list(core.chat_events("nemotron", Lib(), [{"role": "system", "content": "s"}, {"role": "user", "content": "Q?"}],
                                caps={"tools"}))
    got = next(e for e in evs if e["type"] == "done")["answer"]
    check(f"5 answer line kept: {keep!r}", keep in got, got)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
