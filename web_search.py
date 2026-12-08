import json
import os
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser


def enabled():
    """Whether internet search is allowed for the current process."""
    value = os.environ.get("ENABLE_WEB_SEARCH", "1").strip().lower()
    return value in {"1", "true", "yes", "on"}


def provider_name(provider=None):
    name = (provider or os.environ.get("WEB_SEARCH_PROVIDER") or "duckduckgo").strip().lower()
    return name or "duckduckgo"


def search_web(query, limit=5, provider=None):
    """Search the internet for current information. Returns a list of {title, url, snippet} dicts."""
    if not isinstance(query, str) or not query.strip():
        raise RuntimeError("A non-empty search query is required.")
    if not enabled():
        raise RuntimeError("Web search is disabled. Set ENABLE_WEB_SEARCH=1 to enable it.")
    limit = max(1, int(limit or 5))
    provider = provider_name(provider)
    try:
        if provider in {"brave", "brave-search"}:
            return _brave_search(query.strip(), limit)
        if provider in {"duckduckgo", "ddg"}:
            return _duckduckgo_search(query.strip(), limit)
        raise RuntimeError(f"Unsupported web search provider: {provider}. Use 'brave' or 'duckduckgo'.")
    except RuntimeError:
        raise
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Web search failed while contacting {provider}: {getattr(exc, 'reason', exc)}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Web search provider returned invalid JSON for {provider}.") from exc


def _brave_search(query, limit):
    api_key = (os.environ.get("BRAVE_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("BRAVE_API_KEY is required when using the Brave web search provider.")
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({
        "q": query,
        "count": str(min(limit, 10)),
    })
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": api_key,
            "User-Agent": "Survival-LLM/0.1",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as resp:
        data = json.load(resp)
    results = []
    for item in (data.get("web") or {}).get("results") or []:
        title = (item.get("title") or "").strip()
        web_url = (item.get("url") or "").strip()
        snippet = (item.get("description") or item.get("snippet") or "").strip()
        if title and web_url:
            results.append({"title": title, "url": web_url, "snippet": snippet})
    return results[:limit]


def _duckduckgo_search(query, limit):
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as resp:
        html = resp.read().decode("utf-8", "replace")
    parser = _DuckDuckGoResults()
    parser.feed(html)
    if "anomaly-modal" in html or "challenge-form" in html:
        raise RuntimeError("DuckDuckGo requires a verification challenge; online search is unavailable.")
    if not parser.results and "No results found for" not in html:
        raise RuntimeError("DuckDuckGo returned an unrecognized search response.")
    return parser.results[:limit]


class _DuckDuckGoResults(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self.current = None
        self.field = None
        self.depth = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get("class", "").split())
        if self.field and tag not in {"br", "img", "input", "hr", "wbr"}:
            self.depth += 1
        elif tag == "a" and "result__a" in classes:
            href = attrs.get("href", "")
            parsed = urllib.parse.urlsplit(href)
            if parsed.path == "/l/":
                href = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
            self.current = {"title": "", "url": href, "snippet": ""}
            self.field, self.depth, self.text = "title", 1, []
        elif self.current and "result__snippet" in classes:
            self.field, self.depth, self.text = "snippet", 1, []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.field and tag not in {"br", "img", "input", "hr", "wbr"}:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.field:
            self.text.append(data)

    def handle_endtag(self, tag):
        if not self.field:
            return
        self.depth -= 1
        if self.depth:
            return
        self.current[self.field] = "".join(self.text).strip()
        if self.field == "snippet":
            url = urllib.parse.urlsplit(self.current["url"])
            if self.current["title"] and url.scheme in ("http", "https") and url.netloc:
                self.results.append(self.current)
            self.current = None
        self.field = None
