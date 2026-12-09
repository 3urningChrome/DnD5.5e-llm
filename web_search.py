import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request

_key_file = None


def configure_key_file(path):
    """Set the local app's private key file; the terminal can use TAVILY_API_KEY instead."""
    global _key_file
    _key_file = path


def tavily_key():
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if key:
        return key
    if _key_file:
        try:
            with open(_key_file, encoding="utf-8") as f:
                return f.read().strip()
        except FileNotFoundError:
            pass
    return ""


def save_tavily_key(key):
    if not _key_file:
        raise RuntimeError("The Tavily key file is not configured.")
    if not key:
        try:
            os.remove(_key_file)
        except FileNotFoundError:
            pass
        return
    directory = os.path.dirname(_key_file)
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".tavily-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key)
        os.replace(temporary, _key_file)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def enabled():
    """Whether internet search is allowed for the current process."""
    value = os.environ.get("ENABLE_WEB_SEARCH", "1").strip().lower()
    return value in {"1", "true", "yes", "on"}


def provider_name(provider=None):
    name = (provider or os.environ.get("WEB_SEARCH_PROVIDER") or "tavily").strip().lower()
    return name or "tavily"


def available(provider=None):
    """Whether Tavily search may be offered: enabled and a key is configured."""
    return enabled() and provider_name(provider) == "tavily" and bool(tavily_key())


def search_web(query, limit=5, provider=None):
    """Search the internet for current information. Returns a list of {title, url, snippet} dicts."""
    if not isinstance(query, str) or not query.strip():
        raise RuntimeError("A non-empty search query is required.")
    if not enabled():
        raise RuntimeError("Web search is disabled. Set ENABLE_WEB_SEARCH=1 to enable it.")
    limit = max(1, int(limit or 5))
    provider = provider_name(provider)
    if provider != "tavily":
        raise RuntimeError(f"Unsupported web search provider: {provider}. Only 'tavily' is supported.")
    try:
        return _tavily_search(query.strip(), limit)
    except RuntimeError:
        raise
    except urllib.error.HTTPError as exc:
        if provider == "tavily" and exc.code in (401, 403):
            raise RuntimeError("Tavily rejected the API key. Check your key in Online search settings.") from exc
        if provider == "tavily" and exc.code in (429, 432, 433):
            raise RuntimeError(f"Tavily search is rate-limited or out of credits (HTTP {exc.code}).") from exc
        raise RuntimeError(f"Web search failed while contacting {provider} (HTTP {exc.code}).") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Web search failed while contacting {provider}: {getattr(exc, 'reason', exc)}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Web search provider returned invalid JSON for {provider}.") from exc
    except OSError as exc:
        raise RuntimeError(f"Web search failed for {provider}: {exc.strerror or str(exc)}") from exc


def _tavily_search(query, limit):
    key = tavily_key()
    if not key:
        raise RuntimeError("Add a Tavily API key in Online search settings, or set TAVILY_API_KEY.")
    request = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps({"query": query, "search_depth": "basic", "max_results": min(limit, 20),
                         "include_answer": False, "include_raw_content": False}).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=20) as resp:
        data = json.load(resp)
    results = []
    for item in data.get("results", []):
        title, url = (item.get("title") or "").strip(), (item.get("url") or "").strip()
        parsed = urllib.parse.urlsplit(url)
        if title and parsed.scheme in ("http", "https") and parsed.netloc:
            results.append({"title": title, "url": url, "snippet": (item.get("content") or "").strip()})
    return results[:limit]
