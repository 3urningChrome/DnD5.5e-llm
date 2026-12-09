"""Online search requires a key and approval, can be disabled, and its results are cited.

Usage: python tests/web_search_integration_test.py"""
import os
import sys
import json
import tempfile
import threading
import urllib.error
import urllib.request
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
os.environ.pop("TAVILY_API_KEY", None)
os.environ.pop("BRAVE_API_KEY", None)
check("web search is enabled by default", web_search.enabled())
check("default search provider is Tavily", web_search.provider_name() == "tavily")
check("web search is unavailable without a key", not web_search.available())
prompt = core.system_prompt(None)
check("prompt does not offer online search without a key",
      "Do not offer an online search" in prompt, prompt)
calls = []
with patch("web_search.search_web") as search:
    text, event = core.run_tool(object(), "search_web", {"query": "rules"},
                                lambda query, provider: calls.append(query))
check("a stale tool call with a library cannot request approval or send a query",
      not calls and not search.called and "unavailable" in text and event["error"], event)
os.environ["TAVILY_API_KEY"] = "   "
check("a whitespace-only key does not enable search", not web_search.available())
os.environ["TAVILY_API_KEY"] = "test-key"
prompt = core.system_prompt(None)
check("prompt offers online search with a key",
      "each query requires the person's approval" in prompt, prompt)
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


with tempfile.TemporaryDirectory() as directory:
    key_path = os.path.join(directory, "tavily-key")
    web_search.configure_key_file(key_path)
    os.environ.pop("TAVILY_API_KEY", None)
    try:
        web_search.search_web("test")
    except RuntimeError as exc:
        check("missing key gives setup instructions", "Online search settings" in str(exc), exc)
    else:
        check("missing key gives setup instructions", False)
    web_search.save_tavily_key("test-key")
    check("a saved key enables search", web_search.available())
    payload = json.dumps({"results": [{"title": "Guidance", "url": "https://example.test/guidance",
                                       "content": "Current advice."}]})
    with patch("urllib.request.urlopen", return_value=Response(payload)) as request:
        results = web_search.search_web("rules guidance")
    sent = request.call_args.args[0]
    sent_body = json.loads(sent.data)
    check("Tavily basic search sends the key in the authorization header",
          sent.full_url == "https://api.tavily.com/search" and sent.get_header("Authorization") == "Bearer test-key"
          and sent_body["query"] == "rules guidance" and sent_body["search_depth"] == "basic"
          and sent_body["max_results"] == 5, sent_body)
    check("Tavily results are mapped to sources",
          results == [{"title": "Guidance", "url": "https://example.test/guidance", "snippet": "Current advice."}], results)
    with patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError("https://api.tavily.com/search", 401,
                                                                            "unauthorized", {}, None)):
        try:
            web_search.search_web("test")
        except RuntimeError as exc:
            check("invalid key reports an actionable error", "rejected" in str(exc) and "test-key" not in str(exc), exc)
        else:
            check("invalid key reports an actionable error", False)
    web_search.save_tavily_key("")
    check("removing a saved key removes the file", not os.path.exists(key_path))
    check("removing a saved key disables search", not web_search.available())
    web_search.configure_key_file(None)

for other in ("duckduckgo", "brave"):
    os.environ["BRAVE_API_KEY"] = "brave-test-key"
    os.environ["TAVILY_API_KEY"] = "test-key"
    check(f"{other} is not a supported provider", not web_search.available(other))
    try:
        with patch("urllib.request.urlopen") as request:
            web_search.search_web("rules", provider=other)
    except RuntimeError as exc:
        check(f"{other} search is refused without a network request", "Only 'tavily'" in str(exc) and not request.called, exc)
    else:
        check(f"{other} search is refused without a network request", False)
os.environ.pop("BRAVE_API_KEY")
os.environ.pop("TAVILY_API_KEY")
check("a Brave key does not enable Tavily", not web_search.available("tavily"))


searches, tool_lists = [], []
os.environ["TAVILY_API_KEY"] = "test-key"


def fake_search(query, provider=None):
    searches.append(query)
    return [{"title": "Rules guidance", "url": "https://example.test/guidance",
             "snippet": "Use current official guidance."}]


def fake_stream(model, messages, tools, think, options):
    tool_lists.append(tools)
    if len(tool_lists) == 1:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_web", "arguments": {"query": "official rules guidance"}}}]}}
    else:
        yield {"message": {"content": "Follow the official guidance."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


web_search.search_web = fake_search
core._stream = fake_stream
messages = [{"role": "system", "content": prompt},
            {"role": "user", "content": "What is the current official rules guidance?"}]
events = list(core.chat_events("granite", None, messages, caps={"tools"},
                               approve_web=lambda query, provider: query))
done = next(event for event in events if event["type"] == "done")
check("web search tool is provided to a tool-capable model",
      any(tool["function"]["name"] == "search_web" for tool in tool_lists[0]), tool_lists)
check("online results are emitted and cited with their links",
      searches == ["official rules guidance"]
      and any(event["type"] == "web_search" for event in events)
      and "[Rules guidance](https://example.test/guidance)" in done["answer"]
      and done["web_searches"] == [{"query": "official rules guidance", "error": None, "result_count": 1}]
      and done["web_results"] == [{"title": "Rules guidance", "url": "https://example.test/guidance"}], done)

searches.clear()
nudge_rounds = []


def fake_nudge_stream(model, messages, tools, think, options):
    nudge_rounds.append(messages[-1]["content"])
    if len(nudge_rounds) == 1:
        yield {"message": {"content": "I'll look that up."}}
    elif len(nudge_rounds) == 2:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_web", "arguments": {"query": "current rules updates"}}}]}}
    else:
        yield {"message": {"content": "Follow current official guidance."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_nudge_stream
messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "Look up current rules updates."}]
events = list(core.chat_events("granite", None, messages, caps={"tools"},
                               approve_web=lambda query, provider: query))
check("explicit lookup request without a local library is nudged to online search",
      any(event.get("type") == "retry" and event.get("why") == "web_search" for event in events)
      and searches == ["current rules updates"], events)

class Library:
    def search(self, query, topic="any"):
        return []


searches.clear()
nudge_rounds.clear()


def fake_library_stream(model, messages, tools, think, options):
    nudge_rounds.append(messages[-1]["content"])
    if len(nudge_rounds) == 1:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_library", "arguments": {"query": "rules updates"}}}]}}
    elif len(nudge_rounds) == 2:
        yield {"message": {"content": "The library has no current orders."}}
    elif len(nudge_rounds) == 3:
        yield {"message": {"content": "", "tool_calls": [
            {"function": {"name": "search_web", "arguments": {"query": "current rules updates"}}}]}}
    else:
        yield {"message": {"content": "Follow current official guidance."}}
    yield {"done": True, "eval_count": 1, "eval_duration": 1}


core._stream = fake_library_stream
messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "Search online for rules updates."}]
events = list(core.chat_events("granite", Library(), messages, caps={"tools"},
                               approve_web=lambda query, provider: query))
done = next(event for event in events if event["type"] == "done")
check("explicit online request is not satisfied by a local search alone",
      any(event.get("type") == "retry" and event.get("why") == "web_search" for event in events)
      and searches == ["current rules updates"], events)
check("web-only results do not claim no sources were opened",
      "none opened" not in done["answer"] and len(done["web_results"]) == 1, done)

for results, error in [([], None), (None, "Provider unavailable")]:
    tool_lists.clear()

    def failed_or_empty(query, provider=None):
        if error:
            raise RuntimeError(error)
        return results

    web_search.search_web = failed_or_empty
    core._stream = fake_stream
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "Current guidance?"}]
    done = next(event for event in core.chat_events("granite", None, messages, caps={"tools"},
                                                    approve_web=lambda query, provider: query)
                if event["type"] == "done")
    check("empty or failed online searches remain distinguishable",
          done["web_searches"] == [{"query": "official rules guidance", "error": error, "result_count": 0}]
          and done["web_results"] == [], done)

def confident_answer(model, messages, tools, think, options):
    yield {"message": {"content": "The Grappled condition affects speed."}}
    yield {"done": True}


core._stream = confident_answer
messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "How does grappling work?"}]
done = next(event for event in core.chat_events("granite", None, messages, caps={"tools"}) if event["type"] == "done")
check("an answer without an online lookup has no online-search outcome",
      done["web_searches"] == [] and done["web_results"] == [], done)

from app import server  # noqa: E402

os.environ.pop("TAVILY_API_KEY")
with tempfile.TemporaryDirectory() as directory:
    key_path = os.path.join(directory, "tavily-key")
    web_search.configure_key_file(key_path)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    server.PORT = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever)
    thread.start()
    url = f"http://127.0.0.1:{server.PORT}/api/web-search"

    def settings(body=None, authenticated=True):
        headers = {"Content-Type": "application/json"}
        if authenticated:
            headers["X-Token"] = server.TOKEN
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, headers=headers)
        with urllib.request.urlopen(request) as response:
            return json.load(response)

    try:
        settings({"key": "test-key"})
        status = settings()
        check("settings save the key without returning it",
              status["configured"] and "test-key" not in json.dumps(status) and web_search.tavily_key() == "test-key",
              status)
        try:
            settings(authenticated=False)
        except urllib.error.HTTPError as exc:
            check("settings require the app token", exc.code == 403, exc.code)
        else:
            check("settings require the app token", False)
        settings({"remove": True})
        check("settings remove the saved key", not settings()["configured"] and not os.path.exists(key_path))
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
        web_search.configure_key_file(None)

sys.exit(1 if FAILS else 0)
