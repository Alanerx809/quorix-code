"""Providerzy modeli: Ollama (lokalnie) oraz dowolne API zgodne z OpenAI (LM Studio, OpenAI, Groq...)."""
import json
import os

import httpx

from config import CFG


class ProviderError(Exception):
    pass


PROVIDER_DEFS = {
    "ollama":     {"label": "Ollama (lokalnie)",     "kind": "ollama", "local": True,  "base_url": "http://localhost:11434", "env": ""},
    "lmstudio":   {"label": "LM Studio (lokalnie)",  "kind": "openai", "local": True,  "base_url": "http://localhost:1234/v1", "env": ""},
    "llamacpp":   {"label": "llama.cpp server",      "kind": "openai", "local": True,  "base_url": "http://localhost:8080/v1", "env": ""},
    "openai":     {"label": "OpenAI",                "kind": "openai", "local": False, "base_url": "https://api.openai.com/v1", "env": "OPENAI_API_KEY"},
    "openrouter": {"label": "OpenRouter",            "kind": "openai", "local": False, "base_url": "https://openrouter.ai/api/v1", "env": "OPENROUTER_API_KEY"},
    "groq":       {"label": "Groq",                  "kind": "openai", "local": False, "base_url": "https://api.groq.com/openai/v1", "env": "GROQ_API_KEY"},
    "gemini":     {"label": "Google Gemini",         "kind": "openai", "local": False, "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "env": "GEMINI_API_KEY"},
    "deepseek":   {"label": "DeepSeek",              "kind": "openai", "local": False, "base_url": "https://api.deepseek.com/v1", "env": "DEEPSEEK_API_KEY"},
    "mistral":    {"label": "Mistral",               "kind": "openai", "local": False, "base_url": "https://api.mistral.ai/v1", "env": "MISTRAL_API_KEY"},
    "anthropic":  {"label": "Anthropic (warstwa OpenAI-compat)", "kind": "openai", "local": False, "base_url": "https://api.anthropic.com/v1", "env": "ANTHROPIC_API_KEY"},
}

REASONING_HINTS = ("o1", "o3", "o4", "gpt-5", "deepseek-reasoner", "r1", "qwq", "thinking")
NO_NATIVE_THINK = set()   # modele Ollama, które odrzuciły parametr think

THINK_PROMPT = (
    "\n\nTRYB MYŚLENIA: zanim odpowiesz lub wywołasz narzędzie, krótko przeanalizuj problem "
    "wewnątrz <think>...</think> (cel, kroki, ryzyka). Po </think> podaj właściwą odpowiedź. "
    "Tagi narzędzi umieszczaj WYŁĄCZNIE poza blokiem <think>."
)


def all_defs():
    defs = {k: dict(v) for k, v in PROVIDER_DEFS.items()}
    for name, ov in CFG.get("providers", {}).items():
        d = defs.setdefault(name, {"label": ov.get("label", name), "kind": "openai", "local": False,
                                   "base_url": "", "env": "", "custom": True})
        for k in ("base_url", "api_key", "label"):
            if ov.get(k):
                d[k] = ov[k]
    return defs


def get_def(name):
    d = all_defs().get(name) or all_defs()["ollama"]
    d["name"] = name if name in all_defs() else "ollama"
    return d


def api_key(d):
    return d.get("api_key") or (os.environ.get(d.get("env", ""), "") if d.get("env") else "")


def label(name):
    return all_defs().get(name, {}).get("label", name)


def _g(o, k, default=None):
    if o is None:
        return default
    if isinstance(o, dict):
        return o.get(k, default)
    return getattr(o, k, default)


def is_reasoning(model):
    m = model.lower()
    return any(h in m for h in REASONING_HINTS)


def with_think_prompt(messages):
    msgs = [dict(m) for m in messages]
    if msgs and msgs[0]["role"] == "system":
        msgs[0]["content"] += THINK_PROMPT
    return msgs


class ThinkSplitter:
    """Rozdziela strumień na ('thinking', ..) i ('content', ..) według znaczników <think>...</think>."""
    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self):
        self.in_think = False
        self.buf = ""

    def feed(self, text):
        self.buf += text
        out = []
        while True:
            tag = self.CLOSE if self.in_think else self.OPEN
            kind = "thinking" if self.in_think else "content"
            idx = self.buf.find(tag)
            if idx != -1:
                if idx:
                    out.append((kind, self.buf[:idx]))
                self.buf = self.buf[idx + len(tag):]
                self.in_think = not self.in_think
                continue
            keep = 0
            for k in range(min(len(tag) - 1, len(self.buf)), 0, -1):
                if tag.startswith(self.buf[-k:]):
                    keep = k
                    break
            emit = self.buf[:len(self.buf) - keep]
            if emit:
                out.append((kind, emit))
            self.buf = self.buf[len(self.buf) - keep:]
            return out

    def flush(self):
        if self.buf:
            kind = "thinking" if self.in_think else "content"
            out, self.buf = [(kind, self.buf)], ""
            return out
        return []


class OllamaProvider:
    kind = "ollama"

    def __init__(self, d):
        self.d = d
        self.name = d["name"]

    def _client(self, timeout=None):
        import ollama
        return ollama.Client(host=self.d["base_url"], timeout=timeout)

    def list_models(self, timeout=4):
        try:
            res = self._client(timeout).list()
        except Exception as e:
            raise ProviderError(str(e))
        models = _g(res, "models", []) or []
        return [{"name": _g(m, "model") or _g(m, "name"), "size": _g(m, "size", 0)} for m in models]

    def pull(self, name):
        for p in self._client().pull(name, stream=True):
            yield _g(p, "status", ""), _g(p, "completed", 0) or 0, _g(p, "total", 0) or 0

    def show(self, model):
        info = self._client(10).show(model)
        details = _g(info, "details")
        mi = _g(info, "modelinfo") or {}
        ctx = next((v for k, v in dict(mi).items() if str(k).endswith(".context_length")), None)
        return {"family": _g(details, "family"), "params": _g(details, "parameter_size"),
                "quant": _g(details, "quantization_level"), "context": ctx,
                "capabilities": _g(info, "capabilities")}

    def stream(self, messages, model, think):
        client = self._client()
        opts = {k: v for k, v in CFG["ollama_options"].items() if v not in (None, "")}
        native = model not in NO_NATIVE_THINK
        msgs = messages if (native or not think) else with_think_prompt(messages)
        attempt_think = think if native else None
        for attempt in range(2):
            yielded = False
            try:
                kwargs = dict(model=model, messages=msgs, stream=True, options=opts)
                if attempt_think is not None:
                    kwargs["think"] = attempt_think
                if CFG.get("ollama_keep_alive"):
                    kwargs["keep_alive"] = CFG["ollama_keep_alive"]
                splitter = ThinkSplitter()
                for chunk in client.chat(**kwargs):
                    msg = _g(chunk, "message")
                    th = _g(msg, "thinking")
                    if th:
                        yielded = True
                        yield ("thinking", th)
                    c = _g(msg, "content")
                    if c:
                        yielded = True
                        for ev in splitter.feed(c):
                            yield ev
                    if _g(chunk, "done"):
                        ec, ed = _g(chunk, "eval_count") or 0, _g(chunk, "eval_duration") or 0
                        yield ("stats", {"tokens": ec, "tps": (ec / (ed / 1e9)) if ed else 0,
                                         "prompt_tokens": _g(chunk, "prompt_eval_count") or 0})
                for ev in splitter.flush():
                    yield ev
                return
            except Exception as e:
                if not yielded and attempt == 0 and attempt_think is not None and "think" in str(e).lower():
                    NO_NATIVE_THINK.add(model)
                    attempt_think = None
                    if think:
                        msgs = with_think_prompt(messages)
                    continue
                raise ProviderError(str(e))


class OpenAIProvider:
    kind = "openai"

    def __init__(self, d):
        self.d = d
        self.name = d["name"]

    def _headers(self):
        h = {"Content-Type": "application/json"}
        key = api_key(self.d)
        if key:
            h["Authorization"] = f"Bearer {key}"
            if self.name == "anthropic":
                h["x-api-key"] = key
                h["anthropic-version"] = "2023-06-01"
        return h

    def _url(self, path):
        return self.d["base_url"].rstrip("/") + path

    def list_models(self, timeout=None):
        timeout = timeout or (4 if self.d.get("local") else 15)
        try:
            r = httpx.get(self._url("/models"), headers=self._headers(), timeout=timeout)
            if r.status_code >= 400:
                raise ProviderError(f"HTTP {r.status_code}: {r.text[:200]}")
            data = r.json()
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(str(e))
        items = data.get("data", data if isinstance(data, list) else [])
        names = sorted({str(i.get("id") or i.get("name")) for i in items if isinstance(i, dict)})
        return [{"name": n, "size": 0} for n in names]

    def stream(self, messages, model, think):
        reasoning = is_reasoning(model)
        msgs = with_think_prompt(messages) if (think and not reasoning) else messages
        body = {"model": model, "messages": msgs, "stream": True}
        if not reasoning:
            body["temperature"] = CFG.get("remote_temperature", 0.2)
        splitter = ThinkSplitter()
        try:
            with httpx.stream("POST", self._url("/chat/completions"), headers=self._headers(),
                              json=body, timeout=httpx.Timeout(180, connect=10)) as r:
                if r.status_code >= 400:
                    r.read()
                    raise ProviderError(f"HTTP {r.status_code}: {r.text[:500]}")
                for line in r.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except Exception:
                        continue
                    if obj.get("usage"):
                        yield ("stats", {"tokens": obj["usage"].get("completion_tokens", 0), "tps": 0})
                    choice = (obj.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    rc = delta.get("reasoning_content") or delta.get("reasoning")
                    if rc:
                        yield ("thinking", rc)
                    c = delta.get("content")
                    if c:
                        for ev in splitter.feed(c):
                            yield ev
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(str(e))
        for ev in splitter.flush():
            yield ev


def get_provider(name):
    d = get_def(name)
    return OllamaProvider(d) if d["kind"] == "ollama" else OpenAIProvider(d)


def local_models():
    """Przeszukuje wszystkie lokalne providery i zwraca znalezione modele."""
    found = []
    for name, d in all_defs().items():
        if not d.get("local"):
            continue
        try:
            for m in get_provider(name).list_models(timeout=2):
                found.append({"provider": name, "name": m["name"], "size": m["size"]})
        except Exception:
            continue
    return found
