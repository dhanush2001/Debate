"""LLM calls with a disk cache, retries, answer-token logprobs, usage logging, and a
--mock mode for offline testing.

call_llm returns {"text", "lp", "usage", "key"}:
  lp    {letter: prob} over A-E at the answer token (renormalized), or None
  usage {"prompt_tokens", "completion_tokens", "cost"?} for the call that produced it
  key   the cache key (logged per call so pairing can be verified)
"""
import hashlib
import json
import math
import os
import random
import re
import time

LETTERS = "ABCDE"
ANSWER_RE = re.compile(r"Final answer:\s*\(?([A-E])\)?", re.IGNORECASE)  # same as agents.py


def _load_dotenv(path=".env"):
    """Minimal .env loader (KEY=VALUE lines). Existing environment variables win."""
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().removeprefix("export ").strip(), v.strip().strip("'\"")
            if v:
                os.environ.setdefault(k, v)


_load_dotenv()
CACHE_DIR = os.environ.get("DEBATE_CACHE", "cache")


def supports_logprobs(model):
    """OpenAI chat models (direct or via OpenRouter) return token logprobs."""
    m = model.removeprefix("openrouter/")
    return m.startswith(("openai/gpt-", "gpt-"))


def make_key(model, messages, temperature, sample_id=None, extra=None):
    """Cache key. `sample_id` ("<qid>|agent<i>|round<r>|seed<s>", no condition) makes
    different seats independent draws, while the same seat/round/question with identical
    messages is shared across conditions. `extra` holds request options that change the
    output (provider pin, logprobs)."""
    payload = json.dumps({"m": model, "msgs": messages, "t": temperature,
                          "sample_id": sample_id, "extra": extra or None}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _get(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def answer_letter_probs(text, token_logprobs):
    """Find the answer-letter token after the LAST "Final answer:" and return its
    {letter: prob} over A-E (from top_logprobs, renormalized), or None if not found.
    token_logprobs: list of items with .token and .top_logprobs[.token, .logprob]."""
    if not text or not token_logprobs:
        return None
    matches = list(ANSWER_RE.finditer(text))
    if not matches:
        return None
    pos = matches[-1].start(1)                     # char offset of the answer letter
    off = 0
    for item in token_logprobs:
        tok = _get(item, "token") or ""
        if off <= pos < off + len(tok):
            probs = {}
            for alt in _get(item, "top_logprobs") or []:
                letter = (_get(alt, "token") or "").strip().strip("(").strip()
                if letter.upper() in LETTERS and len(letter) == 1:
                    probs[letter.upper()] = probs.get(letter.upper(), 0.0) + math.exp(_get(alt, "logprob"))
            z = sum(probs.values())
            return {k: v / z for k, v in sorted(probs.items())} if z > 0 else None
        off += len(tok)
    return None                                    # token offsets didn't line up with text


def first_token_letter_probs(token_logprobs):
    """{letter: prob} over A-E from the FIRST output token's top_logprobs (renormalized), or
    None. Used for direct-answer calls ("Answer with only the letter")."""
    if not token_logprobs:
        return None
    probs = {}
    for alt in _get(token_logprobs[0], "top_logprobs") or []:
        letter = (_get(alt, "token") or "").strip().strip("(").strip().upper()
        if len(letter) == 1 and letter in LETTERS:
            probs[letter] = probs.get(letter, 0.0) + math.exp(_get(alt, "logprob"))
    z = sum(probs.values())
    return {k: v / z for k, v in sorted(probs.items())} if z > 0 else None


def _mock_reply(messages):
    """Fake model for pipeline tests: picks an option letter seen in the prompt."""
    text = messages[-1]["content"]
    letters = sorted(set(re.findall(r"\(([A-E])\)", text))) or ["A", "B", "C", "D"]
    return f"Short reasoning (mock).\nFinal answer: {random.choice(letters)}"


def call_llm(model, messages, temperature=0.7, mock=False, retries=4, sample_id=None,
             extra=None, lp_mode="final_answer"):
    """extra: request fields (OpenRouter `provider`, `max_tokens`, ...). Part of the key.
    lp_mode: "final_answer" = letter after the last "Final answer:"; "first_token" = the
    first output token (direct-answer calls)."""
    extra = dict(extra or {})
    if supports_logprobs(model):
        extra.update(logprobs=True, top_logprobs=5)
    key = make_key(model, messages, temperature, sample_id, extra)
    if mock:  # never touches the cache
        text = _mock_reply(messages)
        if lp_mode == "first_token":
            text = text.rsplit(" ", 1)[-1]
        return {"text": text, "lp": None, "usage": None, "key": key}
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, key + ".json")
    if os.path.exists(path):
        with open(path) as f:
            c = json.load(f)
        return {"text": c["text"], "lp": c.get("lp"), "usage": c.get("usage"), "key": key}
    import litellm  # imported lazily so --mock works without it

    for attempt in range(retries):
        try:
            resp = litellm.completion(model=model, messages=messages,
                                      temperature=temperature, timeout=120, **extra)
            choice = resp.choices[0]
            text = choice.message.content or ""
            lps = _get(_get(choice, "logprobs"), "content") if _get(choice, "logprobs") else None
            u = resp.usage
            usage = {"prompt_tokens": _get(u, "prompt_tokens"),
                     "completion_tokens": _get(u, "completion_tokens")}
            if _get(u, "cost") is not None:
                usage["cost"] = _get(u, "cost")
            lp = (first_token_letter_probs(lps) if lp_mode == "first_token"
                  else answer_letter_probs(text, lps))
            out = {"text": text, "lp": lp, "usage": usage}
            tmp = f"{path}.{os.getpid()}.tmp"
            with open(tmp, "w") as f:  # atomic write: a crash can't leave a corrupt cache file
                json.dump(out, f)
            os.replace(tmp, path)
            return {**out, "key": key}
        except Exception:  # rate limits, timeouts
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt + random.random())
