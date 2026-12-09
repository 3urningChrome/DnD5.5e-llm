"""The shared answer guidance is included in each system-prompt variant."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402


class Library:
    has_personal = False

    def labels(self):
        return ["SRD"]


REMINDER_RULE = (
    "Add a brief reminder that the response is not official D&D content only when it covers game rules "
    "or an official D&D setting; omit the reminder for other topics."
)

for library, tools in [(None, True), (Library(), False), (Library(), True)]:
    prompt = core.system_prompt(library, tools)
    if REMINDER_RULE not in prompt:
        raise AssertionError(f"Conditional disclaimer guidance missing for library={library is not None}, tools={tools}")

print("all passed")
