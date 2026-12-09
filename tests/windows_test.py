"""Memory and answer checks from the 0.3.0 Windows test and the first code review: forget requests, the forget
guard's false triggers, undo, locked and unreadable files, unseen article ids, last-round tool calls and Sources lines.
No Ollama: a fake model (core._stream) and a fake library.

Usage: .venv/bin/python tests/windows_test.py"""
import errno
import os
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
import memory as mem  # noqa: E402
from memory import Memory, asked_memory, forgets  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


def P(forget=(), change=(), remember=()):
    return {"forget": list(forget), "change": [{"old": o, "new": n} for o, n in change], "remember": list(remember)}


def run(notes, said, plan):
    """Apply a model plan the way core.memory_check does, on a temp memory; return the notes after."""
    d = tempfile.mkdtemp()
    m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
    m.save_text("\n".join(notes))
    list(m.apply(forgets(plan, said, m.notes())))
    return m.notes()


GEN = "Has an elven ranger character"
BASE = ["Daughter Maya is resistant to fire damage.", "The family campaign plan is the most important of their files.", GEN]

# ---- the Windows failure: forget rewrites ----
for new in ["Does not have an elven ranger character.", "Has no character mentioned.", "Has a character.",
            "Forget about my character."]:
    after = run(BASE, "Forget about my character.", P(change=[(GEN + ".", new)]))
    check(f"forget rewrite {new!r} deletes", after == BASE[:2], after)
check("forget, empty plan: the one character note goes", run(BASE, "Forget about my character.", P()) == BASE[:2])
check("delete-note request, empty plan: the character note goes",
      run(BASE, "Please delete the note about my character from your memory.", P()) == BASE[:2])
check("Delete the character note., empty plan", run(BASE, "Delete the character note.", P()) == BASE[:2])
check("delete-note request, subset change", run(BASE, "Please delete the note about my character from your memory.",
                                                 P(change=[(GEN, "Has a character.")])) == BASE[:2])
check("forget + champion stays a change",
      run([GEN], "Forget the elven character, I sold it. I use a dwarven fighter now.",
          P(change=[(GEN, "Has a dwarven fighter character.")])) == ["Has a dwarven fighter character."])

# ---- review 13/14/20/22: false forget triggers ----
for said, notes in [
    ("Don't forget I'm resistant to fire damage.", ["Resistant to fire damage.", "Has two cats."]),
    ("I always forget how much armor my character can carry. She weighs 50 pounds.",
     ["Daughter Maya (7) is resistant to fire damage.", "Has two cats."]),
    ("How do I remove the memory card from my camera?", ["Has a Canon camera.", "Has two cats."]),
    ("How do I remove mold from my memory foam mattress?", ["Sleeps on a memory foam mattress in the basement."]),
    ("Please forget what I said about my son's school.", ["Son Leo (8) has exhaustion.", "Has two cats."]),
    ("Please forget my old address, I don't live there anymore.", ["Prefers short answers.", "Has two cats."]),
    ("Don't forget Maya is resistant to fire damage.", ["Daughter Maya (7) is resistant to fire damage.",
                                                     "Keeps 20 potions in the dungeon.", GEN]),
    ("I forget whether we have a character sheet.", ["Has a character sheet.", "Has two cats."]),
    ("Forget it.", ["Has two cats."]),
]:
    check(f"no deletion: {said!r}", run(notes, said, P()) == notes, run(notes, said, P()))

# ---- review 15/21: negated facts in a (non-)forget message ----
check("don't forget + can't take magic armor saved, exhaustion kept",
      run(["Son Leo (8) has exhaustion.", "Has two cats."], "Please don't forget that my son can't take magic armor.",
          P(remember=["Son can't take magic armor."])) == ["Son Leo (8) has exhaustion.", "Has two cats.",
                                                         "Son can't take magic armor."])
check("forget cold, keep the new fire fact",
      run(["Can't resist cold damage.", "Has two cats."],
          "Forget the note about cold damage. I can't resist fire damage though.",
          P(forget=["Can't resist cold damage."], remember=["Can't resist fire damage."])) ==
      ["Has two cats.", "Can't resist fire damage."])
check("don't forget equipment limitation saved",
      run([], "Don't forget that I can't use shields, I have a staff.",
          P(remember=["Is not able to use shields."])) == ["Is not able to use shields."])
check("don't forget resistance change applied",
      run(["Daughter Maya is resistant to cold damage."], "Don't forget Maya is resistant to fire damage now, not cold damage.",
          P(change=[("Daughter Maya is resistant to cold damage.", "Daughter Maya is resistant to fire damage, not cold damage.")])) ==
      ["Daughter Maya is resistant to fire damage, not cold damage."])

# ---- review 16/17: real updates inside a forget request ----
check("forget darkvision -> spellcasting kept",
      run(["Takes darkvision."], "Forget the darkvision, I stopped it. I'm on spellcasting now.",
          P(change=[("Takes darkvision.", "No longer takes darkvision; now takes spellcasting.")])) ==
      ["No longer takes darkvision; now takes spellcasting."])
check("forget Austin -> Denver kept",
      run(["Lives in Austin, Texas."], "Forget Austin, we moved to Denver.",
          P(change=[("Lives in Austin, Texas.", "Lives in Denver, no longer in Austin.")])) ==
      ["Lives in Denver, no longer in Austin."])
check("forget cats keeps the dog",
      run(["Has two cats and a dog named Rex."], "Forget about the cats, they went to my sister.",
          P(change=[("Has two cats and a dog named Rex.", "Has a dog named Rex.")])) == ["Has a dog named Rex."])
check("forget darkvision keeps spellcasting",
      run(["Takes darkvision and spellcasting."], "Forget the darkvision.",
          P(change=[("Takes darkvision and spellcasting.", "Takes spellcasting.")])) == ["Takes spellcasting."])

# ---- review 18: one note named twice ----
notes = ["Wife Ana takes darkvision.", "Wife Ana takes spellcasting.", "Has two cats."]
check("forget+change of one note deletes only it",
      run(notes, "Forget that Ana takes darkvision, she stopped.",
          P(forget=["Wife Ana takes darkvision."], change=[("Wife Ana takes darkvision.", "Wife Ana no longer takes darkvision.")]))
      == ["Wife Ana takes spellcasting.", "Has two cats."])
notes = [GEN, "elven ranger character manual is in the dungeon drawer."]
check("character forget doesn't take the manual note",
      run(notes, "Forget about my character.", P(forget=[GEN], change=[(GEN, "Does not have an elven ranger character.")]))
      == notes[1:], run(notes, "Forget about my character.",
                         P(forget=[GEN], change=[(GEN, "Does not have an elven ranger character.")])))

# ---- review 19: undo order after deleting several ----
d = tempfile.mkdtemp()
m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
m.save_text("A one\nB two\nC three\nD four\nE five")
evs = list(m.apply({"forget": ["B two", "D four"], "change": [], "remember": []}))
for e in evs:
    m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
check("undo B then D restores order", m.notes() == ["A one", "B two", "C three", "D four", "E five"], m.notes())
m.save_text("A one\nB two\nC three\nD four\nE five")
evs = list(m.apply({"forget": ["B two", "D four"], "change": [], "remember": []}))
for e in reversed(evs):
    m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
check("undo D then B restores order", m.notes() == ["A one", "B two", "C three", "D four", "E five"], m.notes())
m.save_text("A one\nB two")
e = m.change("B two", "")
m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
check("undo last note goes back at the end", m.notes() == ["A one", "B two"], m.notes())

# ---- asked_memory ----
for said, want in [("Remember, Maya can't have fire damage.", True), ("I don't remember the rule.", False),
                   ("Forget about my character.", True), ("Please delete the note about my character from your memory.", True),
                   ("Don't forget I'm exhausted.", True), ("I always forget my keys.", False),
                   ("How do I remove the memory card?", False), ("Can you forget where I live?", True),
                   ("OK, forget the cats.", True)]:
    check(f"asked_memory({said!r}) == {want}", asked_memory(said) == want, asked_memory(said))

# ---- review 24: a writer must not save over notes it couldn't read ----
d = tempfile.mkdtemp()
m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
m.save_text("Keeps 20 potions.\nHas two cats.")
real_open = open
def unreadable_file(path, *args, **kwargs):
    if path == m.path and (not args or args[0] == "rb"):
        raise PermissionError("test: unreadable memory")
    return real_open(path, *args, **kwargs)

with patch("builtins.open", side_effect=unreadable_file):
    try:
        m.add("Has a dog.")
        check("add with unreadable file raises", False, "no exception")
    except PermissionError:
        check("add with unreadable file raises", True)
check("notes intact after failed add", m.notes() == ["Keeps 20 potions.", "Has two cats."], m.notes())

# ---- _write_file removes .part on a failed write ----
real_fsync = os.fsync
os.fsync = lambda fd: (_ for _ in ()).throw(OSError(errno.ENOSPC, "No space left on device"))
try:
    mem._write_file(m.path, "x")
except OSError:
    pass
os.fsync = real_fsync
check("no .part left after a full disk", not os.path.exists(m.path + ".part"))
check("notes intact after full disk", m.notes() == ["Keeps 20 potions.", "Has two cats."], m.notes())


# ---- core: fake model and library ----
class Lib:
    has_personal = False

    def search(self, q, topic=None, limit=8):
        base = 1403312 if "grapple" in q else 1500000 if "character" in q else 2000000 + abs(hash(q)) % 100000
        return [{"id": base + i, "title": "Grappled condition" if base + i == 1403312 else
                 "Character Creation" if base + i == 1500000 else f"T{base + i}", "source": "SRD", "official": True,
                 "snippet": "x" * 360} for i in range(8)]

    def read(self, pid, max_chars=5000):
        title = {1403312: "Grappled condition", 1500000: "Character Creation"}.get(pid, f"T{pid}")
        return {"title": title, "source": "SRD", "official": True, "url": "", "text": "y" * 5000,
                "next_id": None}


script = []


def fake_stream(model, messages, tools, think, options):
    step = script.pop(0)
    if step[0] == "call":
        yield {"message": {"content": step[3] if len(step) > 3 else "",
                           "tool_calls": [{"function": {"name": step[1], "arguments": step[2]}}]}}
    else:
        for piece in [step[1][:10], step[1][10:]]:
            yield {"message": {"content": piece}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_stream


def ask(messages, q, steps):
    script[:] = list(steps)
    messages.append({"role": "user", "content": q})
    core.trim(messages)
    return list(core.chat_events("nemotron", Lib(), messages, caps={"tools"}))


def done(evs):
    return next(e for e in evs if e["type"] == "done")


# review 1/11: ids from earlier questions after trim
msgs = [{"role": "system", "content": "sys"}]
ask(msgs, "How does the Grappled condition work?", [("call", "search_library", {"query": "grappled condition"}),
                                    ("call", "read_article", {"id": 1403312}),
                                    ("say", "A grapple reduces speed.\n\nSources: Grappled condition (SRD)")])
for i in range(8):
    base = 2000000 + abs(hash(f"topic{i}")) % 100000
    ask(msgs, f"Q{i}", [("call", "search_library", {"query": f"topic{i}"}), ("call", "read_article", {"id": base}),
                        ("say", f"answer {i}\n\nSources: T{base} (SRD)")])
check("trim blanked the first question", any(m.get("content") == "Grappled condition (SRD)\n[old result removed]"
                                              for m in msgs))
evs = ask(msgs, "Show me that grapple article.", [("call", "show_article", {"id": 1403312}), ("say", "Opened it.")])
check("show_article of an article read before trim opens", any(e["type"] == "show" for e in evs),
      [e["type"] for e in evs])

# the original Windows bug: an unseen id is refused
msgs = [{"role": "system", "content": "sys"}]
evs = ask(msgs, "My plan?", [("call", "read_article", {"id": 1777777}), ("call", "search_library", {"query": "grapple"}),
                             ("call", "read_article", {"id": 1403312}),
                             ("say", "A grapple reduces speed.\n\nSources: Grappled condition (SRD)")])
check("unseen id refused", [e["title"] for e in evs if e["type"] == "read"] == ["Grappled condition"],
      [e.get("title") for e in evs if e["type"] == "read"])

# last-round calls are not run; an echoed error isn't shown. Since 0.3.4 (issue #2) such an answer gets one more try,
# with the best passages its searches found; only if that fails too is there nothing to show.
msgs = [{"role": "system", "content": "sys"}]
steps = [("call", "search_library", {"query": f"grapple {i}"}) for i in range(core.MAX_TOOL_ROUNDS)]
steps.append(("call", "read_article", {"id": "abc"}))
evs = ask(msgs, "Grapple?", steps + [("say", "A grapple reduces speed.")])
check("last-round call dropped: answered from the passages it found",
      not done(evs)["unfinished"] and done(evs)["answer"].startswith("A grapple reduces speed.")
      and msgs[-1] == {"role": "assistant", "content": "A grapple reduces speed."}, (done(evs), msgs[-1]))
check("the passages it was given show as read, before the retry",
      [e["type"] for e in evs if e["type"] in ("read", "retry")] == ["read"] * 4 + ["retry"],
      [e["type"] for e in evs])
check("the discarded text is kept for the logs", done(evs)["discarded"] == "", done(evs)["discarded"])
evs = ask([{"role": "system", "content": "sys"}], "Grapple?",
          steps + [("say", '<tool_call>{"name": "search_library"}')])
check("last-round call dropped and the second try fails too: unfinished",
      done(evs)["unfinished"] and done(evs)["answer"] == "", done(evs))
steps = [("call", "search_library", {"query": f"grapple {i}"}) for i in range(core.MAX_TOOL_ROUNDS)]
steps.append(("call", "search_library", {"query": "more"}, "Let me check one more source on grappling."))
evs = ask([{"role": "system", "content": "sys"}], "Grapple?", steps + [("say", "Let me check one more source.")])
check("review 5: preamble before a dropped call, twice, is unfinished", done(evs)["unfinished"], done(evs)["answer"])
evs = ask([{"role": "system", "content": "sys"}], "Grapple?",
          [("call", "search_library", {"query": "grapple"}), ("say", core.NO_PASSAGE), ("say", core.NO_PASSAGE)])
check("echoed tool error, twice, is unfinished, answer empty", done(evs)["unfinished"] and done(evs)["answer"] == "",
      done(evs))
evs = ask([{"role": "system", "content": "sys"}], "Grapple?",
          [("call", "search_library", {"query": "grapple"}), ("say", core.NO_PASSAGE), ("say", "A grapple reduces speed.")])
check("echoed tool error, then an answer from the passages", done(evs)["answer"].startswith("A grapple reduces speed."),
      done(evs)["answer"])


def answer_for(text, read_ids=(1403312,), seen_q="grapple"):
    steps = [("call", "search_library", {"query": seen_q})]
    steps += [("call", "read_article", {"id": i}) for i in read_ids]
    steps.append(("say", text))
    return done(ask([{"role": "system", "content": "sys"}], "Q?", steps))["answer"]


BODY = "Store one gallon per person per day."
cases = [
    # review 2/7: id-only citations
    (BODY + "\n\nSources: [id 1403312]; [id 1403313]", "Sources: Grappled condition (SRD); T1403313 (SRD)"),
    (BODY + "\n\n**Sources:** (id 1403312)", "Sources: Grappled condition (SRD)"),
    (BODY + "\n\nSources:\n- [id 1403312]\n- [id 1403313]", "Sources: Grappled condition (SRD); T1403313 (SRD)"),
    (BODY + "\n\nSources: 1403312 (SRD)", "Sources: Grappled condition (SRD)"),
    # review 3/10: titles not doubled
    (BODY + "\n\nSources: Grappled condition [1403312]", "Sources: Grappled condition"),
    (BODY + "\n\nSources: Grappled condition (SRD) [1403312]", "Sources: Grappled condition (SRD)"),
    (BODY + "\n\nSources: Grappled condition (1403312)", "Sources: Grappled condition"),
    (BODY + "\n\nSources: Grappled condition (passage 1403312)", "Sources: Grappled condition"),
    (BODY + "\n\nSources: Grappled condition (SRD, id 1403312)", "Sources: Grappled condition (SRD)"),
    (BODY + "\n\nSources: Grappled condition, id: 1403312", "Sources: Grappled condition"),
    (BODY + "\n\nSources: passage 1403312 (Grappled condition)", "Sources: Grappled condition (SRD)"),
    (BODY + "\n\nSources: SRD grappled condition (ids 1403312, 1403313, etc.)", "Sources: SRD grappled condition"),
    # review 6: an id proves the paraphrased title was read
    (BODY + "\n\nSources: Grappled condition details (id 1403312)", "Sources: Grappled condition details"),
    # review 8: one per line in the search-result format
    (BODY + "\n\nSources:\n[id 1403312] Grappled condition (SRD)\n[id 1403313] T1403313 (SRD)",
     "Sources: Grappled condition (SRD); T1403313 (SRD)"),
    # plain correct line unchanged
    (BODY + "\n\nSources: Grappled condition (SRD)", "Sources: Grappled condition (SRD)"),
]
for text, want in cases:
    got = answer_for(text)
    check(f"sources {text.split(chr(10)*2, 1)[1][:60]!r}", got.endswith(want) and got.count("Sources") == 1
          and got.startswith(BODY), got)

# body id remarks go; numbers in text stay
got = answer_for("The SRD articles (ids 1403312, 1403313, etc.) cover it. Speed is reduced (1 turn).\n\n"
                 "Sources: Grappled condition (SRD)")
check("body id remark removed, (1 turn) kept", "(ids" not in got and "(1 turn)" in got, got)
got = answer_for("Call 1-800-222-1222 (Player Guide). ZIP 94110.\n\nSources: Grappled condition (SRD)")
check("phone and ZIP untouched", "1-800-222-1222" in got and "94110" in got, got)

# review 9: an ordinary "Source:" label on the last line isn't a citation
for text, keep in [("1. Choose a class.\n2. Choose equipment. Source: your background or class.",
                    "your background or class"),
                   ("- Spell components. Sources: a component pouch, a focus, or listed materials.",
                    "a component pouch, a focus")]:
    got = answer_for(text)
    check(f"inline label kept: {keep!r}", keep in got and got.rstrip().endswith("Sources: Grappled condition (SRD)"), got)
got = answer_for("A grapple reduces speed. Sources: Grappled condition (SRD)")
check("inline real citation moved to its own line", got == "A grapple reduces speed.\n\nSources: Grappled condition (SRD)",
      got)

# ---- round 2 ----
# 26: undo trailing notes in order
d = tempfile.mkdtemp()
m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
for order in ("forward", "reverse"):
    m.save_text("A one\nB two\nC three\nD four")
    evs = list(m.apply({"forget": ["C three", "D four"], "change": [], "remember": []}))
    for e in (evs if order == "forward" else list(reversed(evs))):
        m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
    check(f"undo trailing C,D {order}", m.notes() == ["A one", "B two", "C three", "D four"], m.notes())
    m.save_text("A one\nB two\nC three\nD four")
    evs = list(m.apply({"forget": ["B two", "C three", "D four"], "change": [], "remember": []}))
    for e in (evs if order == "forward" else list(reversed(evs))):
        m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
    check(f"undo B,C,D {order}", m.notes() == ["A one", "B two", "C three", "D four"], m.notes())

# 13: a bare Sources heading with plain rows / other bullets
for text in [BODY + "\n\n**Sources:**\nGrappled condition (SRD)\nT1403313 (SRD)",
             BODY + "\n\nSources:\n– Grappled condition (SRD)\n– T1403313 (SRD)",
             BODY + "\n\nSources:\n+ Grappled condition (SRD)\n+ T1403313 (SRD)"]:
    got = answer_for(text)
    check(f"bare heading rows kept as the model's list: {text[len(BODY):][:40]!r}", got == text and got.count("Sources") == 1, got)
got = answer_for(BODY + "\n\nSources:\nMade Up Article (SRD)\nAnother Fake (Publisher)")
check("bare heading with made-up rows replaced whole", got == BODY + "\n\nSources: Grappled condition (SRD)", got)

# 16/20: real ID numbers in the text stay
got = answer_for("Your character sheet (ID 4471203) records damage. Keep your campaign number [ID: 123456789] "
                 "handy.\n\nSources: Grappled condition (SRD)")
check("person's own ID numbers kept", "(ID 4471203)" in got and "[ID: 123456789]" in got, got)
got = answer_for("Dwarven 100891 manual says 20 feet.\n\nSources: Grappled condition (SRD); T1403313 (SRD)")
check("model number in text kept", "Dwarven 100891" in got, got)

# 17/19/25: the memory step runs for memory requests without "my", and after an unfinished answer
class Mem:
    ai_writes = True
    def __init__(self): self.ran = 0
    def notes(self): return ["Has an elven ranger character."]
    def apply(self, plan):
        self.ran += 1
        return iter(())
for q, steps in [("Delete the note about the character.", [("say", "OK.")]),
                 ("Stop remembering the cats.", [("say", "OK.")]),
                 ("Remember that I have type 1 exhaustion.", [("call", "search_library", {"query": "exhaustion"}), ("say", ""),
                                                            ("say", "")])]:  # the empty answer gets a second try
    mm = Mem()
    script[:] = list(steps) + [("say", '{"forget": [], "change": [], "remember": []}')]
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": q}]
    evs = list(core.chat_events("nemotron", Lib(), msgs, caps={"tools"}, memory=mm))
    check(f"memory step runs: {q!r}", mm.ran == 1, [e["type"] for e in evs])
mm = Mem()
script[:] = [("say", "A grapple reduces speed.")]
list(core.chat_events("nemotron", Lib(), [{"role": "system", "content": "s"}, {"role": "user", "content": "How does grappling work?"}],
                      caps={"tools"}, memory=mm))
check("no memory step for an impersonal question", mm.ran == 0)

# 18: a refused id stays refused after trim
msgs = [{"role": "system", "content": "sys"}]
ask(msgs, "Q1", [("call", "read_article", {"id": 1777777}), ("say", "answer\n\nSources: none (from my own knowledge)")])
for i in range(8):
    base = 2000000 + abs(hash(f"topic{i}")) % 100000
    ask(msgs, f"Q{i}", [("call", "search_library", {"query": f"topic{i}"}), ("call", "read_article", {"id": base}),
                        ("say", f"answer {i}\n\nSources: T{base} (SRD)")])
evs = ask(msgs, "Again?", [("call", "read_article", {"id": 1777777}), ("say", "ok")])
check("refused id still refused after trim", not any(e["type"] == "read" for e in evs), [e["type"] for e in evs])

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
