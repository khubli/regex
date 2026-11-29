"""The LLM provider interface. Job logic calls `complete`, never a provider SDK.

    provider = llm.from_env()                # REGEX_LLM_PROVIDER, REGEX_LLM_MODEL
    data = provider.complete(prompt, schema, files=[path_to_pdf])

Every provider takes a prompt, a JSON schema and optional files (a PDF or text the
model must read), and returns a dict that has been checked against the schema here,
whichever provider produced it. The JSON object is pulled out of the reply before it
is checked, since a model sometimes wraps it in other text. A reply that fails the
check is asked for once more, then the call fails.

Providers:
  claude_cli   `claude -p` on a subscription (CLAUDE_CODE_OAUTH_TOKEN). Files are read
               with Claude Code's own Read tool, which handles PDFs, scanned ones too.
               ANTHROPIC_API_KEY must not be set, or the command line bills that key.
  anthropic    The Claude API over HTTPS (ANTHROPIC_API_KEY). PDFs go as document blocks.
  openrouter   OpenRouter over HTTPS (OPENROUTER_API_KEY). PDFs go as file parts.
  fake         Returns canned replies; for tests.
"""
import base64
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request

import jsonschema

DEFAULT_MODELS = {"claude_cli": "sonnet", "anthropic": "claude-sonnet-5-5"}    # OpenRouter needs REGEX_LLM_MODEL
TIMEOUT = 600


class LLMError(RuntimeError):
    pass


def extract_json(text: str):
    """The first complete JSON object in text, or LLMError."""
    dec = json.JSONDecoder()
    i = text.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(text, i)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        i = text.find("{", i + 1)
    raise LLMError("no JSON object in the reply")


def _instructions(schema) -> str:
    return ("\n\nAnswer with one JSON object only, no other text, matching this JSON schema:\n"
            + json.dumps(schema, indent=1))


def _schema_error(err) -> str:
    """Where the answer broke the schema and which rule, never the answer's own text: it reaches the logs."""
    where = "".join("[%d]" % p if isinstance(p, int) else ".%s" % p for p in err.absolute_path) or "the answer"
    return "%s breaks the schema's %s rule (%s)" % (where.lstrip("."), err.validator, json.dumps(err.validator_value)[:80])


class Provider:
    name = "base"

    def __init__(self, model=None):
        self.model = model or DEFAULT_MODELS.get(self.name)
        if not self.model:
            raise LLMError("REGEX_LLM_MODEL must be set for %s" % self.name)

    def raw(self, prompt: str, files: list) -> str:     # pragma: no cover - per provider
        raise NotImplementedError

    def complete(self, prompt: str, schema: dict, files=()) -> dict:
        files = [pathlib.Path(f) for f in files]
        full = prompt + _instructions(schema)
        last = None
        for attempt in range(2):
            reply = self.raw(full if attempt == 0 else full + "\n\nYour last answer was not valid: %s. Answer again." % last, files)
            try:
                data = extract_json(reply)
                jsonschema.validate(data, schema)
                return data
            except jsonschema.ValidationError as err:
                last = _schema_error(err)
            except LLMError as err:
                last = str(err)[:300]
        raise LLMError("reply failed the schema twice: %s" % last)


class ClaudeCLI(Provider):
    name = "claude_cli"

    def raw(self, prompt, files):
        if os.environ.get("ANTHROPIC_API_KEY"):
            raise LLMError("ANTHROPIC_API_KEY is set; claude -p would bill it instead of the subscription")
        exe = shutil.which("claude")
        if not exe:
            raise LLMError("the claude command is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            names = []
            for f in files:                         # copy so the model's Read tool sees only these files
                dst = pathlib.Path(tmp) / f.name
                shutil.copyfile(f, dst)
                names.append(dst.name)
            if names:
                prompt = ("Read these files in the current folder with the Read tool before answering, every page: %s\n\n"
                          % ", ".join(names)) + prompt
            cmd = [exe, "-p", "--output-format", "json", "--model", self.model, "--max-turns", "12",
                   "--allowedTools", "Read", "--disallowedTools", "Bash,Edit,Write,WebFetch,WebSearch"]
            try:
                r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=tmp, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                raise LLMError("claude -p timed out")
        if r.returncode != 0:
            raise LLMError("claude -p exited %d: %s" % (r.returncode, (r.stderr or r.stdout)[-300:]))
        try:
            out = json.loads(r.stdout)
        except json.JSONDecodeError:
            raise LLMError("claude -p did not return its JSON envelope")
        if out.get("is_error"):
            raise LLMError("claude -p reported an error: %s" % str(out.get("result"))[:300])
        return out.get("result") or ""


def _post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers=dict(headers, **{"content-type": "application/json"}))
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise LLMError("%s answered %d: %s" % (url.split("/")[2], e.code, e.read()[:300]))
    except (urllib.error.URLError, TimeoutError) as e:
        raise LLMError("%s: %s" % (url.split("/")[2], e))


def _is_pdf(f):
    return f.suffix.lower() == ".pdf"


class Anthropic(Provider):
    name = "anthropic"

    def raw(self, prompt, files):
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        content = []
        for f in files:
            if _is_pdf(f):
                content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                               "data": base64.b64encode(f.read_bytes()).decode()}})
            else:
                content.append({"type": "text", "text": "File %s:\n%s" % (f.name, f.read_text(encoding="utf-8"))})
        content.append({"type": "text", "text": prompt})
        out = _post("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"},
                    {"model": self.model, "max_tokens": 8000, "messages": [{"role": "user", "content": content}]})
        return "".join(b.get("text", "") for b in out.get("content", []))


class OpenRouter(Provider):
    name = "openrouter"

    def raw(self, prompt, files):
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise LLMError("OPENROUTER_API_KEY is not set")
        content = []
        for f in files:
            if _is_pdf(f):
                content.append({"type": "file", "file": {"filename": f.name, "file_data":
                                "data:application/pdf;base64," + base64.b64encode(f.read_bytes()).decode()}})
            else:
                content.append({"type": "text", "text": "File %s:\n%s" % (f.name, f.read_text(encoding="utf-8"))})
        content.append({"type": "text", "text": prompt})
        out = _post("https://openrouter.ai/api/v1/chat/completions", {"authorization": "Bearer " + key},
                    {"model": self.model, "messages": [{"role": "user", "content": content}]})
        try:
            return out["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise LLMError("OpenRouter reply had no message")


class Fake(Provider):
    """Replies from a list, in order. Records the prompts and files it was given."""
    name = "fake"

    def __init__(self, replies, model="fake-1"):
        super().__init__(model)
        self.replies = list(replies)
        self.calls = []

    def raw(self, prompt, files):
        self.calls.append((prompt, [f.name for f in files]))
        if not self.replies:
            raise LLMError("fake provider has no replies left")
        r = self.replies.pop(0)
        return r if isinstance(r, str) else json.dumps(r)


PROVIDERS = {p.name: p for p in (ClaudeCLI, Anthropic, OpenRouter)}


def from_env(env=os.environ) -> Provider:
    name = env.get("REGEX_LLM_PROVIDER") or "claude_cli"
    if name not in PROVIDERS:
        raise LLMError("REGEX_LLM_PROVIDER must be one of %s" % ", ".join(PROVIDERS))
    return PROVIDERS[name](env.get("REGEX_LLM_MODEL") or None)
