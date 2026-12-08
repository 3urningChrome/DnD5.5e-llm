"""Online search is offered by default, can be disabled, and its results are cited.

Usage: python tests/web_search_integration_test.py"""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
import web_search  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    if not ok:
        FAILS.append(name)


os.environ.pop("ENABLE_WEB_SEARCH", None)
os.environ.pop("WEB_SEARCH_PROVIDER", None)
check("web search is enabled by default", web_search.enabled())
check("default search provider needs no API key", web_search.provider_name() == "duckduckgo")
prompt = core.system_prompt(None)
check("prompt offers online search by default when local sources are absent",
      "search_web" in prompt and "local library lacks enough relevant information" in prompt, prompt)
os.environ["ENABLE_WEB_SEARCH"] = "0"
check("prompt does not claim online search is available when disabled",
      "search_web" not in core.system_prompt(None), core.system_prompt(None))
os.environ["ENABLE_WEB_SEARCH"] = "1"

class Response:
    def __init__(self, html):
        self.html = html

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return self.html.encode()


html = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.test%2Fsafety">'
        'Emergency <b>guidance</b></a><a class="result__snippet">Use <b>official</b> guidance.</a>')
with patch("urllib.request.urlopen", return_value=Response(html)):
    results = web_search.search_web("emergency guidance")
check("default provider parses result links and snippets without a key",
      results == [{"title": "Emergency guidance", "url": "https://example.test/safety",
                   "snippet": "Use official guidance."}], results)
with patch("urllib.request.urlopen", return_value=Response('<form id="challenge-form"></form>')):
    try:
        web_search.search_web("emergency guidance")
    except RuntimeError as exc:
        check("provider challenge reports an error", "verification challenge" in str(exc), exc)
    else:
        check("provider challenge reports an error", False)

searches, tool_lists = [], []


def fake_search(query):
    searches.append(query)
    return [{"title": "Emergency guidance", "url": "https://example.test/guidance",
             "snippet": "Use current official guidance."}]


def fake_stream(model, messages, tools, think, options):
    tool_lists.append(tools)
    if len(tool_lists) == 1:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_web", "arguments": {"query": "official emergency guidance"}}}]}}
    else:
        yield {"message": {"content": "Follow the official guidance."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


web_search.search_web = fake_search
core._stream = fake_stream
messages = [{"role": "system", "content": prompt},
            {"role": "user", "content": "What is the current official emergency guidance?"}]
events = list(core.chat_events("granite", None, messages, caps={"tools"}))
done = next(event for event in events if event["type"] == "done")
check("web search tool is provided to a tool-capable model",
      any(tool["function"]["name"] == "search_web" for tool in tool_lists[0]), tool_lists)
check("online results are emitted and cited with their links",
      searches == ["official emergency guidance"]
      and any(event["type"] == "web_search" for event in events)
      and "[Emergency guidance](https://example.test/guidance)" in done["answer"], done)

searches.clear()
nudge_rounds = []


def fake_nudge_stream(model, messages, tools, think, options):
    nudge_rounds.append(messages[-1]["content"])
    if len(nudge_rounds) == 1:
        yield {"message": {"content": "I'll look that up."}}
    elif len(nudge_rounds) == 2:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_web", "arguments": {"query": "current emergency orders"}}}]}}
    else:
        yield {"message": {"content": "Follow current official guidance."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_nudge_stream
messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "Look up current emergency orders."}]
events = list(core.chat_events("granite", None, messages, caps={"tools"}))
check("explicit lookup request without a local library is nudged to online search",
      any(event.get("type") == "retry" and event.get("why") == "web_search" for event in events)
      and searches == ["current emergency orders"], events)

sys.exit(1 if FAILS else 0)
