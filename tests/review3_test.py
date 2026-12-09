"""Memory checks from the third code review: negative preference facts kept, what's left of a forgotten note kept,
forget phrasings, and the memory step for follow-ups that name someone in the notes. No Ollama.

Usage: .venv/bin/python tests/review3_test.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
from memory import Memory, asked_memory, forgets  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


def P(forget=(), change=(), remember=()):
    return {"forget": list(forget), "change": [{"old": o, "new": n} for o, n in change], "remember": list(remember)}


def run(notes, said, plan):
    d = tempfile.mkdtemp()
    m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
    m.save_text("\n".join(notes))
    list(m.apply(forgets(plan, said, m.notes())))
    return m.notes()


GEN = "Has an elven ranger character."
CATS = "Has two cats."

# 1/10: a partial-forget rewrite that keeps a negative fact keeps it
for notes, said, old, new in [
    (["Son Leo (8) has exhaustion and is not vaccinated against poison."], "Forget about Leo's exhaustion, he grew out of it.",
     None, "Son Leo (8) is not vaccinated against poison."),
    (["Son Leo (8) has exhaustion and no damage resistances."], "Forget about Leo's exhaustion.", None,
     "Son Leo (8) has no damage resistances."),
    (["Son Leo (8) has exhaustion and has never had poison."], "Please forget Leo's exhaustion.", None,
     "Son Leo (8) has never had poison."),
    (["Uses magic armor during combat."], "Forget the magic armor, my character cannot use it anymore.", None,
     "Can't take magic armor anymore."),
    (["Maya can have magic armor."], "Forget that Maya can have magic armor, she can't.", None, "Maya can't have magic armor."),
    (["Takes darkvision and can't take shields."], "Forget the darkvision, I stopped it.", None, "Can't take shields."),
    (["Daughter Maya (7) is resistant to fire damage and can't have cold damage."], "Forget the fire damage resistance.", None,
     "Daughter Maya (7) can't have cold damage."),
]:
    got = run(notes + [CATS], said, P(change=[(notes[0], new)]))
    check(f"1 kept: {new!r}", got == [new, CATS], got)

# 2/11/13: negated facts under remember are saved
for notes, said, forget, rem in [
    (["Daughter Maya (7) goes to Lincoln school."], "Forget about Maya's school. She can't have cold damage, though.",
     ["Daughter Maya (7) goes to Lincoln school."], "Maya can't have cold damage."),
    (["Takes darkvision."], "Forget that I take darkvision. I can't take shields either.", ["Takes darkvision."],
     "Can't take shields."),
    (["Son Leo (8) goes to Lincoln Elementary."], "Forget my son's school. He can't take magic armor, it makes his exhaustion worse.",
     ["Son Leo (8) goes to Lincoln Elementary."], "Son Leo can't take magic armor (worsens his exhaustion)."),
    (["Daughter Maya (7) is resistant to fire damage and can't have cold damage."], "Forget the fire damage resistance.",
     ["Daughter Maya (7) is resistant to fire damage and can't have cold damage."], "Daughter Maya (7) can't have cold damage."),
    (["Takes darkvision and can't take shields."], "Forget the darkvision, I stopped it.",
     ["Takes darkvision and can't take shields."], "Can't take shields."),
    (["Uses magic armor during combat."], "Forget the magic armor, my character cannot use it anymore.",
     ["Uses magic armor during combat."], "Can't take magic armor."),
]:
    got = run(notes + [CATS], said, P(forget=forget, remember=[rem]))
    check(f"2 saved: {rem!r}", rem in got and not any(n == notes[0] for n in got), got)

# 3/12: forget the whole note + remember what's left keeps what's left
for note, said, rem in [
    ("Maya takes cold damage and is resistant to fire damage.", "Forget that Maya takes cold damage.",
     "Maya is resistant to fire damage."),
    ("Takes darkvision and spellcasting.", "Forget that I take darkvision.", "Takes spellcasting."),
    ("Son Leo (8) goes to Lincoln Elementary and has exhaustion.", "Forget what I said about my son's school.",
     "Son Leo (8) has exhaustion."),
    ("Daughter Maya (7) is resistant to fire damage.", "Forget Maya's age.", "Daughter Maya is resistant to fire damage."),
    ("Wife Ana takes darkvision.", "Please forget my wife's name.", "Wife takes darkvision."),
]:
    got = run([note, CATS], said, P(forget=[note], remember=[rem]))
    check(f"3 rest kept: {rem!r}", got == [rem, CATS], got)
got = run([GEN, CATS], "Forget about my character.", P(forget=[GEN], remember=[GEN]))
check("3 echo of the forgotten note isn't saved back", got == [CATS], got)

# 4/15: a change that won't replace the note doesn't cancel the forget
got = run([GEN, CATS], "Forget the elven character, I sold it. I use a dwarven fighter now.",
          P(forget=[GEN], change=[(GEN, "Has an elven ranger character. Uses a dwarven fighter character.")]))
check("4 tacked-on change: elven gone, Champion saved", GEN not in got and "Uses a dwarven fighter character." in got, got)
got = run(["Takes darkvision.", CATS], "Forget the darkvision, I stopped it. I'm on spellcasting now.",
          P(forget=["Takes darkvision."], change=[("Takes darkvision.", "Takes spellcasting now.")]))
check("4 unusable rewrite: darkvision still forgotten", "Takes darkvision." not in got, got)
got = run(["Lives in Austin, Texas.", CATS], "Please forget my old address.",
          P(forget=["Lives in Austin, Texas."], change=[("Lives in Austin, Texas.", "Lives in Austin, Texas.")]))
check("4 echo change: address still forgotten", got == [CATS], got)

# 7/14: the "Has a character." rewrite with wider or unpunctuated requests
for said in ["Forget about my old character.", "Forget my elven character, it's gone.",
             "Forget about my character since I sold it.", "Forget my character I sold it",
             "forget about my character I sold it last week", "Forget my character we dont have it anymore"]:
    got = run([GEN, CATS], said, P(change=[(GEN, "Has a character.")]))
    check(f"7 'Has a character.' deleted: {said!r}", got == [CATS], got)
got = run(["Takes darkvision and spellcasting.", CATS], "forget the darkvision I take spellcasting now",
          P(change=[("Takes darkvision and spellcasting.", "Takes spellcasting.")]))
check("14 unpunctuated: spellcasting kept", got == ["Takes spellcasting.", CATS], got)
got = run([GEN, CATS], "Please forget the character and the cats.",
          P(change=[(GEN, "Has a character.")], forget=[CATS]))
check("7 two items: both gone", got == [], got)
got = run([GEN, CATS], "Forget the brand of my character.", P(change=[(GEN, "Has a character.")]))
check("7 brand only: 'Has a character.' kept", got == ["Has a character.", CATS], got)

# the three Windows shapes still delete
for new in ["Does not have an elven ranger character.", "Has no character mentioned.", "Has a character.",
            "Forget about my character."]:
    got = run([GEN, CATS], "Forget about my character.", P(change=[(GEN, new)]))
    check(f"Windows shape deletes: {new!r}", got == [CATS], got)
got = run([GEN, CATS], "Forget about my character.", P(remember=["Does not have a character anymore."]))
check("remember 'Does not have a character anymore.': character forgotten", got == [CATS], got)

# 5/6/9/16: phrasing
for said, want in [("Make a note that Maya is resistant to fire damage.", True), ("Please note Maya is resistant to fire damage.", True),
                   ("Add to your notes that Leo has exhaustion.", True), ("Write down that Leo has exhaustion.", True),
                   ("Keep a note that Ana takes darkvision.", True), ("Take note: Ana takes darkvision.", True),
                   ("Write down the steps for CPR for me.", False), ("Jot down a packing list for a 72 hour kit.", False),
                   ("Take note of what symptoms to watch for?", False),
                   ("Delete the character note.", True), ("Can you delete the character note?", True),
                   ("Remove the cat note.", True), ("Get rid of the character note.", True), ("Delete the last note.", True),
                   ("Clear my notes about the character.", True), ("Clear your memory.", True), ("Erase your memory.", True),
                   ("Please clear your memory.", True), ("Wipe your memory.", True), ("Clear all your notes.", True),
                   ("Erase all notes.", True), ("Reset your memory.", True), ("Erase everything about my character.", True),
                   ("Clear the memory foam mattress of mold?", False), ("How do I clear the memory on my camera?", False),
                   ("Note the color of the smoke.", False)]:
    check(f"asked_memory({said!r}) == {want}", asked_memory(said) == want, asked_memory(said))

# 8: undo puts a deleted note back next to its nearest neighbour
d = tempfile.mkdtemp()
m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
m.save_text("A one\nB two\nC three\nD four")
evs = list(m.apply({"forget": ["B two"], "change": [{"old": "C three", "new": "C three hundred"}], "remember": []}))
e = next(e for e in evs if e["action"] == "delete")
m.undo("delete", "", e["old"], e.get("at"), e.get("before", []), e.get("after", []))
check("8 undo next to its nearest neighbour", m.notes() == ["A one", "B two", "C three hundred", "D four"], m.notes())


# 17: follow-ups that name someone from the notes, or he/she after a family message, get the memory step
class Mem:
    ai_writes = True

    def __init__(self, notes):
        self._notes, self.ran = notes, 0

    def notes(self):
        return self._notes

    def apply(self, plan):
        self.ran += 1
        return iter(())


def fake_stream(model, messages, tools, think, options):
    yield {"message": {"content": "OK." if tools is not None or "DnD Rules Assistant" not in messages[-1]["content"]
                       else '{"forget": [], "change": [], "remember": []}'}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_stream
for history, q, notes, want in [
    ([], "Leo is resistant to cold damage too. Is that a problem in the campaign?", ["Son Leo (8) has exhaustion."], True),
    (["My son Leo is 8 and has exhaustion."], "Actually he's 9, not 8. How much magic armor can he have?", [], True),
    ([], "Ana plays a level 3 wizard. Can she use magic armor?", ["Wife Ana takes darkvision."], True),
    ([], "How does grappling work?", ["Son Leo (8) has exhaustion."], False),
    ([], "What does the Red Cross say about characters?", ["Has an elven ranger character."], False),
]:
    mm = Mem(notes)
    msgs = [{"role": "system", "content": "sys"}]
    for h in history:
        msgs += [{"role": "user", "content": h}, {"role": "assistant", "content": "ok"}]
    msgs.append({"role": "user", "content": q})
    list(core.chat_events("nemotron", None, msgs, caps=set(), memory=mm))
    check(f"17 memory step for {q!r} == {want}", (mm.ran == 1) == want, mm.ran)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
