"""Memory checks from the second code review: number corrections, partial forgets, negated rewrites, forget and
remember phrasings. No Ollama.

Usage: .venv/bin/python tests/review2_test.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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


GEN = "Has an elven ranger character"
CATS = "Has two cats."

# 1. numbers under 3 characters are invisible to _stems: a corrected number "says less" and becomes a deletion
for notes, said, old, new in [
    (["Has 2 spell slots.", CATS], "Forget the 2 spell slots, my total is 4 spell slots now.", "Has 2 spell slots.",
     "Has 4 spell slots."),
    (["Daughter Maya (8) is resistant to fire damage.", CATS], "Forget what I said about Maya's age, she's 7.",
     "Daughter Maya (8) is resistant to fire damage.", "Daughter Maya (7) is resistant to fire damage."),
    (["Son Leo (9) has exhaustion.", CATS], "Forget I said that, he's 8.", "Son Leo (9) has exhaustion.", "Son Leo (8) has exhaustion."),
]:
    got = run(notes, said, P(change=[(old, new)]))
    check(f"1 number correction kept: {said!r}", got == [new, CATS], got)

# 2. the request names whose fact it is ("my son's school"): a change that keeps the rest is deleted whole
for notes, said, old, new in [
    (["Son Leo (8) goes to Lincoln Elementary and has exhaustion.", CATS], "Forget what I said about my son's school.",
     "Son Leo (8) goes to Lincoln Elementary and has exhaustion.", "Son Leo (8) has exhaustion."),
    (["Daughter Maya (7) is resistant to fire damage.", CATS], "Forget my daughter's age.",
     "Daughter Maya (7) is resistant to fire damage.", "Daughter Maya is resistant to fire damage."),
    (["Wife Ana takes darkvision.", CATS], "Remove my wife's name from your notes.", "Wife Ana takes darkvision.",
     "Wife takes darkvision."),
]:
    got = run(notes, said, P(change=[(old, new)]))
    check(f"2 partial forget keeps the rest: {said!r}", got == [new, CATS], got)

# 3. a negated rewrite that still holds another fact is deleted whole
for notes, said, old, new in [
    (["Takes darkvision and spellcasting."], "Forget the darkvision.", "Takes darkvision and spellcasting.",
     "Takes spellcasting, no longer darkvision."),
    (["Has two cats and a dog named Rex."], "Forget about the dog, he died last month.",
     "Has two cats and a dog named Rex.", "Has two cats and no dog."),
    (["Maya is resistant to fire damage and cold damage."],
     "Forget about it, Maya isn't resistant to cold damage after all, just fire damage.",
     "Maya is resistant to fire damage and cold damage.", "Maya is resistant to fire damage, not cold damage."),
]:
    got = run(notes, said, P(change=[(old, new)]))
    check(f"3 negated rewrite keeps the other fact: {said!r}", got == [new], got)

# 4. the empty-plan fallback
got = run(["Last poison shot was in 2019.", CATS], "Forget the last thing I told you.", P())
check("4 fallback: 'last thing' doesn't delete the poison note", got == ["Last poison shot was in 2019.", CATS], got)
got = run(["Character sheet is in the hall closet.", CATS], "Forget the first thing I said.", P())
check("4 fallback: 'first thing' doesn't delete the combat rules note", got == ["Character sheet is in the hall closet.", CATS],
      got)
got = run([GEN, "Daughter Maya (7) is resistant to fire damage."],
          "Forget the character for now. How long will my wizard rest?", P())
check("4 fallback: 'forget X for now' + question deletes nothing", GEN in got, got)
got = run(["Daughter Maya (7) goes to Lincoln school and is resistant to fire damage.", CATS],
          "Forget my daughter's school.", P())
check("4 fallback: doesn't delete a note that also holds an resistance", len(got) == 2, got)
got = run(["Has two cats and a dog named Rex.", "Lives in Austin, Texas."], "Forget that I have a dog.", P())
check("4 fallback: doesn't delete the cats with the dog", any("cats" in n for n in got), got)

# 5. Memory.apply's handled set
got = run(["Takes darkvision and spellcasting.", CATS], "Forget the darkvision.",
          P(forget=["Takes darkvision and spellcasting."], change=[("Takes darkvision and spellcasting.", "Takes spellcasting.")]))
check("5 forget + real change of the same note keeps the new fact", "Takes spellcasting." in got, got)
notes = [GEN, "elven ranger character manual is in the dungeon drawer."]
got = run(notes, "Forget about my character.",
          P(forget=[GEN + "."], change=[(GEN, "Does not have an elven ranger character.")]))
check("5 same note named with and without a period: manual note stays", got == notes[1:], got)
got = run(["Wife Ana takes darkvision.", "Wife Ana takes spellcasting."], "Forget that Ana takes darkvision.",
          P(forget=["Wife Ana takes darkvision.", "Wife Ana takes darkvision"]))
check("5 forget listed twice (period differs): spellcasting stays", got == ["Wife Ana takes spellcasting."], got)

# 6. forget requests FORGET_ASK misses: the Windows rewrite is saved, and the page says nothing
for said in ["Just forget about my character.", "Please, forget about my character.", "I'd like you to forget my character.",
             "You can forget about my character now.", "Can you also forget my character?",
             "Thanks, and please forget about my character.", "Erase my character from memory.", "Delete my character."]:
    got = run([GEN + ".", CATS], said, P(change=[(GEN + ".", "Does not have an elven ranger character.")]))
    check(f"6 forget rewrite deletes: {said!r}", got == [CATS], got)
    check(f"6 asked_memory({said!r})", asked_memory(said), False)

# 7. remember requests REMEMBER_ASK misses (e30dad4's ASKED caught them): no "Memory didn't change" when nothing saved
for said in ["Make sure you remember Maya can't have fire damage.", "I'd like you to remember that I'm exhausted.",
             "Just remember that I'm exhausted.", "Please, remember that I'm exhausted."]:
    check(f"7 asked_memory({said!r})", asked_memory(said), False)

# 8. "Save" at a sentence start: a food question gets "Memory didn't change"
for said in ["Save the milk or toss it? Our power was out 8 hours.", "Save or toss: my wizard was off 6 hours, is the chicken ok?"]:
    check(f"8 not a memory request: {said!r}", not asked_memory(said), True)

# 9. a forgotten note restated as gone only under "remember"
got = run([GEN, CATS], "Forget about my character.", P(remember=["Does not have a character anymore."]))
check("9 remember-only 'Does not have a character anymore.': character forgotten", got == [CATS], got)

# 10. forget the whole note (as the new prompt says) + remember what's left: apply's gone filter drops the rest
got = run(["Takes darkvision and spellcasting.", CATS], "Forget the darkvision.",
          P(forget=["Takes darkvision and spellcasting."], remember=["Takes spellcasting."]))
check("10 remaining fact re-added after forgetting a combined note", "Takes spellcasting." in got, got)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
