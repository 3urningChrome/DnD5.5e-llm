"""Checks from the 0.3.1 Windows test: the memory step must not save the person's question as a note, and a Sources
line made of tool calls (written instead of looking anything up) must not reach the answer.
No Ollama: a fake model (core._stream) and a fake library.

Usage: .venv/bin/python tests/windows031_test.py"""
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


rounds = []  # what the fake model streams on each call


def fake_stream(model, messages, tools, think, options):
    yield from rounds.pop(0)
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_stream


def say(text):
    return {"message": {"content": text}}


def call(name, args):
    return {"message": {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}}


# ---- the memory step keeps facts about the person, not their questions ----
def remembered(said, reply, notes=()):
    d = tempfile.mkdtemp()
    m = Memory(os.path.join(d, "m.txt"), os.path.join(d, "s.json"))
    m.save_text("\n".join(notes))
    rounds[:] = [[say(reply)]]
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": said}, {"role": "assistant", "content": "ok"}]
    list(core.memory_check("nemotron", msgs, m, None, {}))
    return m.notes()


GEN_Q = "How can I play a character?"
check("the question itself isn't saved (Windows: 2 of 2 times)",
      remembered(GEN_Q, '{"forget": [], "change": [], "remember": ["How can I play a character?"]}') == [])
check("nor the question without its question mark",
      remembered(GEN_Q, '{"forget": [], "change": [], "remember": ["How can I play a character"]}') == [])
check("a fact said on the way to a question is still saved",
      remembered("I have an elven character. How can I play it?",
                 '{"forget": [], "change": [], "remember": ["Has an elven character."]}') == ["Has an elven character."])
got = remembered("My son Leo is 8 and has exhaustion. Can he use a a short rest?",
                 '{"forget": [], "change": [], "remember": ["Son Leo (8) has exhaustion.", '
                 '"Can he use a a short rest?"]}')
check("the fact stays, the question goes", got == ["Son Leo (8) has exhaustion."], got)
got = remembered("Is my character safe in the dungeon?",
                 '{"forget": [], "change": [{"old": "Has an elven character.", "new": "Is my character safe in the dungeon?"}], '
                 '"remember": []}', notes=["Has an elven character."])
check("a note isn't changed into a question", got == ["Has an elven character."], got)
check("a statement with no question nearby is kept",
      remembered("My daughter Maya is 7 and resistant to fire damage.",
                 '{"forget": [], "change": [], "remember": ["Daughter Maya (7) is resistant to fire damage."]}')
      == ["Daughter Maya (7) is resistant to fire damage."])
for note, said, want in [("How can I play a character?", GEN_Q, True),
                         ("“How can I play a character?”", GEN_Q, True),
                         ("How can I play a character", GEN_Q, True),
                         ("Has an elven character.", "I have an elven character. How can I play it?", False),
                         ("Resistant to fire damage.", "Can you remember that I'm resistant to fire damage?", False),
                         ("Lives in Austin, Texas.", "We live in Austin, Texas. What should I do in a dungeon?", False)]:
    check(f"_is_question({note!r}) == {want}", core._is_question(note, said) == want, core._is_question(note, said))


# ---- Sources lines made of tool calls ----
class Lib:
    has_personal = False

    def labels(self):
        return ["SRD"]

    def search(self, query, topic="any", limit=8):
        return [{"id": 1403312, "title": "Character creation", "source": "SRD", "official": True,
                 "snippet": "A character can explore a dungeon."}]

    def read(self, pid, max_chars=5000):
        return {"title": "Character creation", "source": "SRD", "official": True, "url": "",
                "text": "A character can explore a dungeon.", "next_id": None}


def answer(steps):
    rounds[:] = steps
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "How does the Grappled condition work?"}]
    return next(e for e in core.chat_events("nemotron", Lib(), msgs, caps={"tools"}) if e["type"] == "done")["answer"]


FAKE = ("Sources: search_library (character grappled condition dungeon), search_library (combat rules combat), "
        "read_article (SRD combat rules)")
BODY = "A grappled creature has reduced speed."
got = answer([[say(f"{FAKE}\n\n{BODY}\n\nSources: none (from my own knowledge)")]])
check("the tool-call Sources line at the top goes (Windows, Think harder off)",
      "search_library" not in got and "read_article" not in got and got.startswith("A grappled creature"), got)
check("one Sources line is left: the model's own, saying it used none", got.count("Sources:") == 1 and got.endswith(
      "Sources: none (from my own knowledge)"), got)
got = answer([[say(f"{BODY}\n\n{FAKE}")]])
check("a tool-call Sources line at the end is replaced too",
      "search_library" not in got and got.endswith("Sources: none (from its own knowledge)"), got)
got = answer([[call("search_library", {"query": "character dungeon"})], [call("read_article", {"id": 1403312})],
              [say("A character can explore a dungeon.\n\nSources: read_article (Character creation, SRD)")]])
check("after a real lookup, the line names what it read", got.endswith("Sources: Character creation (SRD)"), got)
got = answer([[call("search_library", {"query": "character dungeon"})], [call("read_article", {"id": 1403312})],
              [say("A character can explore a dungeon.\n\nSources: Character creation (SRD)")]])
check("a normal Sources line stays as it was", got == "A character can explore a dungeon.\n\nSources: Character creation (SRD)", got)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
