"""The memory file and the AI's plans: odd JSON, duplicates, placeholders, questions, today-only facts, a merge with
the person's edits, Windows encodings, a full memory and the off switch. No Ollama.

Usage: .venv/bin/python tests/storage_test.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from memory import Memory, HEADER
import core
d = tempfile.mkdtemp()
def fresh(notes, name):
    m = Memory(os.path.join(d, name + ".txt"), os.path.join(d, name + ".json")); m.save_text("\n".join(notes)); return m
def run(m, reply):
    return [(e["action"], e.get("note") or e.get("old")) for e in m.apply(core.memory_plan(reply))]
checks = []
def check(label, cond, extra=""):
    checks.append(cond)
    if not cond: print("FAIL", label, extra)
m = fresh(["Lives in Austin, Texas.", "Son Leo (9) has type 1 exhaustion.", "Has an elven character."], "a")
run(m, '{"forget": "Lives in Austin, Texas."}'); check("string forget", m.notes() == ["Son Leo (9) has type 1 exhaustion.", "Has an elven character."], m.notes())
ev = run(m, '{"remember": "Has a dog."}'); check("string remember", m.notes()[-1] == "Has a dog." and len(ev) == 1, ev)
run(m, '{"forget": ["L", "i", "v"]}'); check("letters", len(m.notes()) == 3)
run(m, '{"remember": true}'); check("bool", len(m.notes()) == 3)
m = fresh(["Daughter Maya is 7."], "b"); run(m, '{"remember": ["Daughter Maya (7) has type 1 exhaustion."]}'); check("extend", m.notes() == ["Daughter Maya (7) has type 1 exhaustion."], m.notes())
m = fresh(["Daughter Maya (7) is resistant to fire damage."], "c"); run(m, '{"remember": ["Daughter Maya (7) is resistant to cold damage."]}'); check("2nd resistance", len(m.notes()) == 2)
run(m, '{"remember": ["Maya is resistant to fire damage."]}'); check("restate", len(m.notes()) == 2)
m = fresh(["Takes darkvision.", "Has a cat named Rex."], "e")
run(m, '{"change": [{"old": "Takes darkvision.", "new": "No longer takes darkvision; now takes spellcasting."}]}'); check("no longer", "No longer takes darkvision; now takes spellcasting." in m.notes(), m.notes())
run(m, '{"change": [{"old": "Has a cat named Rex.", "new": "No pets; resistant to cats."}]}'); check("no pets", "No pets; resistant to cats." in m.notes())
m = fresh(["Lives at 12 Oak St, Austin."], "f"); run(m, '{"change": [{"old": "Lives in Austin", "new": "No location stored."}]}'); check("placeholder", "No location stored." not in m.notes())
run(m, '{"remember": ["None"]}'); check("None", m.notes() == ["Lives at 12 Oak St, Austin."])
m = fresh(["Has a dog."], "g"); run(m, '{"remember": ["Prefers short answers, with at most one follow-up question."]}'); check("pref", len(m.notes()) == 2)
run(m, '{"remember": ["Asked about combat rules in the wizard."]}'); check("question", len(m.notes()) == 2)
run(m, '{"remember": ["Asked to be called Sam."]}'); check("Sam", len(m.notes()) == 3)
run(m, '{"remember": ["Character is poisoned now."]}'); check("today", len(m.notes()) == 3)
m = fresh(["#1 rule: darkvision lives in the blue cooler", "Has two cats."], "h"); check("#", len(m.notes()) == 2)
m = fresh(["Has a dog.", "Has a cat named Rex."], "i"); ev = run(m, '{"change": [{"old": "Has a cat named Rex.", "new": "has a dog."}]}'); check("dup change", ev == [("delete", "Has a cat named Rex.")], ev)
m.undo("delete", old="Has a cat named Rex."); check("undo", len(m.notes()) == 2)
m = fresh(["Has an elven ranger character.", "Lives in Austin, Texas."], "j"); base = "\n".join(m.notes())
run(m, '{"forget": ["Lives in Austin, Texas."], "change": [{"old": "Has an elven ranger character.", "new": "Has a dwarven fighter character."}]}')
notes, kept, dropped = m.save_text(base + "\nHas a dog.", base); check("merge", notes == ["Has a dog.", "Has a dwarven fighter character."], notes)
p = os.path.join(d, "k.txt"); open(p, "wb").write(HEADER.encode() + "Lives in K\xf6ln\n".encode("cp1252")); check("cp1252", Memory(p, p + ".json").notes() == ["Lives in Köln"])
open(p, "wb").write((HEADER + "José\n").encode("utf-16")); check("utf16", Memory(p, p + ".json").notes() == ["José"])
old_header = "# Previous app memory: notes that the Previous app app's local AI keeps about the person using it.\n"
open(p, "w", encoding="utf-8").write(old_header + HEADER.splitlines()[1] + "\nPrefers short answers.\n")
check("previous header", Memory(p, p + ".json").notes() == ["Prefers short answers."])
m = fresh([f"Note {i}: " + "x" * 280 for i in range(21)], "l"); ev = run(m, '{"remember": ["Has a character."]}'); check("full", ev == [("full", "Has a character.")], ev)
m.set_ai_writes(False); check("off", list(m.apply(core.memory_plan('{"remember": ["Has a cat."]}'))) == [])
print(f"{sum(checks)}/{len(checks)} storage checks passed")
sys.exit(0 if all(checks) else 1)
