"""IBM watsonx.ai client for IBM Granite models (chat, tool calling, JSON replies).

Env (set as secrets, never in code):
  WATSONX_API_KEY      IBM Cloud API key               (IBM_CLOUD_API_KEY also accepted)
  WATSONX_PROJECT_ID   watsonx.ai project id
  WATSONX_URL          default https://us-south.ml.cloud.ibm.com   (use your region's URL)
  ATLAS_MODEL_GRANITE  default ibm/granite-3-3-8b-instruct  -> run `python scripts/check_models.py` to see the ids your account offers
  WATSONX_API_VERSION  default 2024-10-08

Verified against IBM's docs: POST {url}/ml/v1/text/chat?version=..., Bearer token, body {model_id, project_id, messages, tools, tool_choice_option},
response choices[0].message.tool_calls[{id, function:{name, arguments(JSON string)}}].
NOT verified (no network from the build sandbox): the IAM token call and the format of tool-result messages. If the server rejects the
tool-result message, chat() retries once with the results folded into plain text, so it still works."""
import json, os, time, urllib.error, urllib.request, urllib.parse

IAM_URL = os.getenv("WATSONX_IAM_URL", "https://iam.cloud.ibm.com/identity/token")
_tok = {"v": None, "exp": 0.0}


def _env(*names):
    for n in names:
        v = os.getenv(n, "").strip()
        if v and not v.lower().startswith(("your", "<", "xxx")):
            return v
    return ""


def available():
    return bool(_env("WATSONX_API_KEY", "IBM_CLOUD_API_KEY") and _env("WATSONX_PROJECT_ID"))


def base_url():
    return (_env("WATSONX_URL") or "https://us-south.ml.cloud.ibm.com").rstrip("/")


_found = {}  # model id discovered from your region's catalogue when the configured one is not available


def model():
    return _found.get("id") or _env("ATLAS_MODEL_GRANITE") or "ibm/granite-3-3-8b-instruct"


def _get(url, headers, timeout=40):
    """GET returning parsed JSON. Overridden in tests."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def pick_granite(specs):
    """Best Granite chat model from a foundation_model_specs list: chat-capable, not withdrawn, newest version, smaller sizes first (faster)."""
    import re
    best = None
    for sp in specs:
        mid = sp.get("model_id", "")
        if "granite" not in mid or "guardian" in mid or "vision" in mid or "embedding" in mid or "code" in mid: continue
        if any(l.get("id") == "withdrawn" for l in sp.get("lifecycle", [])): continue
        fn = {f.get("id") for f in sp.get("functions", [])}
        if fn and "text_chat" not in fn: continue
        ver = []
        for t in mid.split("granite-")[-1].split("-"):
            if not t.isdigit(): break
            ver.append(int(t))
        ver = tuple(ver) or (0,)
        size = int((re.findall(r"(\d+)b", mid) or ["99"])[0])
        key = (ver, -size)
        if best is None or key > best[0]: best = (key, mid)
    return best[1] if best else None


def discover():
    """Ask watsonx which models this project/region offers and remember the best Granite. Returns its id or None."""
    h = {"Authorization": f"Bearer {token()}", "Accept": "application/json"}
    specs = _get(f"{base_url()}/ml/v1/foundation_model_specs?version={version()}&limit=200", h).get("resources", [])
    mid = pick_granite(specs)
    if mid: _found["id"] = mid
    return mid


def version():
    return _env("WATSONX_API_VERSION") or "2024-10-08"


def _post(url, body, headers, timeout=90):
    """Returns parsed JSON. Overridden in tests. Raises urllib.error.HTTPError with the response body readable via e.read()."""
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def token():
    if _tok["v"] and time.time() < _tok["exp"] - 60:
        return _tok["v"]
    body = urllib.parse.urlencode({"grant_type": "urn:ibm:params:oauth:grant-type:apikey", "apikey": _env("WATSONX_API_KEY", "IBM_CLOUD_API_KEY")}).encode()
    r = _post(IAM_URL, body, {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    _tok["v"], _tok["exp"] = r["access_token"], float(r.get("expiration") or time.time() + 3000)
    return _tok["v"]


def _parts(m):
    """watsonx chat takes content as typed parts; tool messages and tool_calls pass through."""
    m = dict(m)
    if m.get("role") in ("system", "user", "assistant") and isinstance(m.get("content"), str):
        m["content"] = [{"type": "text", "text": m["content"]}] if m["content"] else []
        if not m["content"] and not m.get("tool_calls"):
            m["content"] = [{"type": "text", "text": ""}]
    if m.get("role") == "assistant" and not m.get("content"):
        m.pop("content", None)
    return m


def _flatten(messages):
    """Fallback when the server rejects role=tool messages: fold calls + results into plain text."""
    out, pending = [], {}
    for m in messages:
        if m.get("tool_calls"):
            for c in m["tool_calls"]:
                pending[c["id"]] = c["function"]
            continue
        if m.get("role") == "tool":
            f = pending.get(m.get("tool_call_id"), {})
            out.append({"role": "user", "content": f"TOOL RESULT for {f.get('name', 'tool')}({f.get('arguments', '')}):\n{m.get('content', '')}\n"
                                                   "Answer using only the tool results above."})
        else:
            out.append(m)
    return out


def _call(messages, tools, max_tokens, temperature):
    body = {"model_id": model(), "project_id": _env("WATSONX_PROJECT_ID"), "messages": [_parts(m) for m in messages],
            "max_tokens": max_tokens, "temperature": temperature}
    if tools:
        body["tools"], body["tool_choice_option"] = tools, "auto"
    h = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json", "Accept": "application/json"}
    return _post(f"{base_url()}/ml/v1/text/chat?version={version()}", body, h)


def chat(messages, tools=None, max_tokens=900, temperature=0.0):
    """messages: [{'role','content'(str)}] (+ assistant tool_calls / role=tool). Returns the assistant message dict:
    {'content': str, 'tool_calls': [{'id','function':{'name','arguments'}}] or None}."""
    try:
        try:
            r = _call(messages, tools, max_tokens, temperature)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 404 and "model" in body.lower() and not _found:
                try:
                    found = discover()
                except Exception:
                    found = None
                if not found:
                    raise RuntimeError(f"watsonx HTTP 404: model '{model()}' is not available in your region and none could be found: {body[:200]}") from None
                r = _call(messages, tools, max_tokens, temperature)
            else:
                e.read = lambda b=body.encode(): b
                raise
    except urllib.error.HTTPError as e:
        if e.code in (400, 422) and any(m.get("role") == "tool" for m in messages):
            r = _call(_flatten(messages), None, max_tokens, temperature)
        else:
            raise RuntimeError(f"watsonx HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from None
    msg = r["choices"][0]["message"]
    c = msg.get("content")
    text = "".join(p.get("text", "") for p in c if isinstance(p, dict)) if isinstance(c, list) else (c or "")
    return {"content": text, "tool_calls": msg.get("tool_calls") or None}


def parse_json(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("\n") + 1:] if "\n" in t else t
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a:
        raise ValueError("Granite returned no JSON object: " + text[:120])
    return json.loads(t[a:b + 1])


def json_call(system, user, schema=None, max_tokens=1200):
    s = system + " Reply with ONE JSON object only, no prose, no code fences."
    if schema:
        s += " It must match this JSON schema: " + json.dumps(schema)[:1800]
    return parse_json(chat([{"role": "system", "content": s}, {"role": "user", "content": user}], max_tokens=max_tokens)["content"])


def text_call(system, user, max_tokens=900):
    return chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=max_tokens)["content"]
