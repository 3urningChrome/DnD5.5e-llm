"""A change that names part of a note changes only that part, and a rewrite keeps separate facts it would drop
(a resistance beside a spell-slot count). No Ollama.

Usage: .venv/bin/python tests/partial_change_test.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from memory import Memory, forgets  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


def run(notes, said, plan):
    d = tempfile.mkdtemp()
    m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
    m.save_text("\n".join(notes))
    list(m.apply(forgets(plan, said, m.notes())))
    return m.notes()


def C(old, new):
    return {"forget": [], "change": [{"old": old, "new": new}], "remember": []}


got = run(["Has 2 spell slots and is resistant to fire damage."], "My character gained 4 spell slots.",
          C("Has 2 spell slots", "Has 4 spell slots"))
check("spell slots spliced, resistance kept", got == ["Has 4 spell slots and is resistant to fire damage."], got)
got = run(["Daughter Maya (7) weighs 50 lb and is resistant to fire damage."], "Maya weighs 55 lb now.",
          C("Maya weighs 50 lb", "Maya weighs 55 lb"))
check("weight: resistance note kept", any("fire damage" in n for n in got) and any("55" in n for n in got), got)
got = run(["Son Leo (8) has exhaustion and is resistant to cold damage."], "Leo turned 9.", C("Son Leo (8)", "Son Leo (9)"))
check("age spliced", got == ["Son Leo (9) has exhaustion and is resistant to cold damage."], got)
got = run(["Has 2 spell slots and is resistant to fire damage."], "My spell slots went up.",
          C("Has 2 spell slots", "Has 4 spell slots and is resistant to fire damage."))
check("new already whole: no doubling", got == ["Has 4 spell slots and is resistant to fire damage."], got)
got = run(["Has 2 spell slots and is resistant to fire damage."], "Forget the spell slots.",
          {"forget": ["Has 2 spell slots"], "change": [], "remember": []})
check("partial forget doesn't delete the resistance", any("fire damage" in n for n in got), got)
got = run(["Has an elven ranger character"], "Forget about my character.",
          {"forget": ["Has an elven ranger character."], "change": [], "remember": []})
check("whole-note forget still deletes", got == [], got)
got = run(["Has a dog.", "Takes darkvision."], "", C("Takes darkvision.", "Takes spellcasting."))
check("whole-note change still rewrites", got == ["Has a dog.", "Takes spellcasting."], got)
got = run(["Has 2 spell slots and is resistant to fire damage."], "My character gained 4 spell slots.",
          C("Has 2 spell slots and is resistant to fire damage.", "Has 4 spell slots."))
check("whole rewrite keeps the resistance", got == ["Has 4 spell slots and is resistant to fire damage."], got)
got = run(["Son Leo (8) has exhaustion and is resistant to cold damage."], "Leo is 9 now.",
          C("Son Leo (8) has exhaustion and is resistant to cold damage.", "Son Leo (9) has exhaustion."))
check("age rewrite keeps the cold resistance", got == ["Son Leo (9) has exhaustion and is resistant to cold damage."], got)
got = run(["Has two cats and has a dog named Rex."], "Forget about the cats, they went to my sister.",
          C("Has two cats and has a dog named Rex.", "Has a dog named Rex."))
check("forget request: dropped part stays dropped", got == ["Has a dog named Rex."], got)
got = run(["Lives in Austin, Texas."], "We moved to Denver.", C("Lives in Austin, Texas.", "Lives in Denver, Colorado."))
check("move: nothing re-added", got == ["Lives in Denver, Colorado."], got)
got = run(["Has exhaustion and no damage resistances."], "Turns out I'm resistant to fire damage.",
          C("Has exhaustion and no damage resistances.", "Has exhaustion and is resistant to fire damage."))
check("correction: old 'no resistances' not re-added", got == ["Has exhaustion and is resistant to fire damage."], got)
print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
