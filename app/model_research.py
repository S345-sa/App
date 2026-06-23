"""Work out which input format a given AI model handles best.

No model list is hard-coded. When asked about a model, we research it live with
Claude (optionally using the web_search server tool) and return a structured
verdict, cached to disk so we don't re-research the same model every time. When
the API is unavailable we fall back to a clearly-labelled, low-confidence
heuristic instead of failing.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass

from . import config, formats


@dataclass
class ModelFormatProfile:
    model_name: str
    best_format: str            # canonical id, always one we can produce
    acceptable_formats: list[str]
    reasoning: str
    confidence: float           # 0..1
    researched: bool            # True if a live model answered
    source: str                 # "claude+web" | "claude" | "cache" | "heuristic-fallback"
    retrieved_at: float

    def to_dict(self) -> dict:
        return asdict(self)


_PRODUCIBLE = tuple(formats.target_ids())          # markdown, html, text, pdf
_ALL_FORMATS = tuple(formats.known_ids())

_lock = threading.Lock()
_mem_cache: dict[str, ModelFormatProfile] | None = None


# --------------------------------------------------------------------------- #
# Disk cache
# --------------------------------------------------------------------------- #

def _load_cache() -> dict[str, ModelFormatProfile]:
    global _mem_cache
    if _mem_cache is not None:
        return _mem_cache
    cache: dict[str, ModelFormatProfile] = {}
    try:
        if config.CACHE_FILE.exists():
            raw = json.loads(config.CACHE_FILE.read_text("utf-8"))
            for key, val in raw.items():
                cache[key] = ModelFormatProfile(**val)
    except Exception:
        cache = {}
    _mem_cache = cache
    return cache


def _save_cache(cache: dict[str, ModelFormatProfile]) -> None:
    try:
        config.ensure_dirs()
        serializable = {k: v.to_dict() for k, v in cache.items()}
        config.CACHE_FILE.write_text(json.dumps(serializable, indent=2), "utf-8")
    except Exception:
        pass


def _cache_key(model_name: str) -> str:
    return re.sub(r"\s+", " ", model_name.strip().lower())


def clear_cache() -> None:
    global _mem_cache
    with _lock:
        _mem_cache = {}
        _save_cache({})


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

# A researcher is any callable (model_name) -> dict|None. Swappable for tests.
Researcher = "callable returning dict with best_format/acceptable_formats/reasoning/confidence"


def research(
    model_name: str,
    *,
    use_cache: bool = True,
    researcher=None,
) -> ModelFormatProfile:
    """Return a :class:`ModelFormatProfile` for ``model_name``."""
    key = _cache_key(model_name)
    if not key:
        return _heuristic(model_name, "No model name was provided.")

    if use_cache:
        cache = _load_cache()
        hit = cache.get(key)
        if hit and (time.time() - hit.retrieved_at) < config.RESEARCH_TTL_SECONDS:
            return ModelFormatProfile(**{**hit.to_dict(), "source": "cache"})

    fn = researcher or _claude_researcher
    profile: ModelFormatProfile
    try:
        raw = fn(model_name)
        profile = _build_profile(model_name, raw) if raw else _heuristic(
            model_name, "Research returned no result; using a safe default."
        )
    except Exception as exc:  # never let research crash the request
        profile = _heuristic(model_name, f"Live research unavailable ({exc}); using a safe default.")

    if profile.researched:
        with _lock:
            cache = _load_cache()
            cache[key] = profile
            _save_cache(cache)
    return profile


# --------------------------------------------------------------------------- #
# Building / validating a profile from raw researcher output
# --------------------------------------------------------------------------- #

def _build_profile(model_name: str, raw: dict) -> ModelFormatProfile:
    best = formats.normalize(raw.get("best_format")) if raw.get("best_format") else None
    if best not in _PRODUCIBLE:
        # If the researcher picked something we can't emit (or nothing usable),
        # map to the closest producible format, defaulting to markdown.
        best = _coerce_to_producible(best) or "markdown"

    acceptable: list[str] = []
    for item in raw.get("acceptable_formats") or []:
        norm = formats.normalize(item)
        if norm and norm in _ALL_FORMATS and norm not in acceptable:
            acceptable.append(norm)
    if best not in acceptable:
        acceptable.insert(0, best)

    try:
        confidence = float(raw.get("confidence", 0.7))
    except (TypeError, ValueError):
        confidence = 0.7
    confidence = max(0.0, min(1.0, confidence))

    return ModelFormatProfile(
        model_name=model_name,
        best_format=best,
        acceptable_formats=acceptable,
        reasoning=str(raw.get("reasoning") or "").strip() or "No explanation provided.",
        confidence=confidence,
        researched=True,
        source=str(raw.get("_source") or "claude"),
        retrieved_at=time.time(),
    )


def _coerce_to_producible(fmt: str | None) -> str | None:
    if fmt in _PRODUCIBLE:
        return fmt
    # Source-only rich formats are best represented as Markdown for an LLM.
    if fmt in ("docx", "rtf", "epub", "rst", "latex"):
        return "markdown"
    if fmt in ("json", "xml", "csv"):
        return "text"
    return None


def _heuristic(model_name: str, why: str) -> ModelFormatProfile:
    return ModelFormatProfile(
        model_name=model_name or "(unknown)",
        best_format="markdown",
        acceptable_formats=["markdown", "text", "html"],
        reasoning=(
            "Most modern language models extract text most reliably from Markdown "
            "(clear headings, lists and tables, minimal markup). " + why
        ),
        confidence=0.3,
        researched=False,
        source="heuristic-fallback",
        retrieved_at=time.time(),
    )


# --------------------------------------------------------------------------- #
# The live Claude researcher
# --------------------------------------------------------------------------- #

def _research_instructions() -> str:
    producible = ", ".join(_PRODUCIBLE)
    every = ", ".join(_ALL_FORMATS)
    return (
        "You determine which document INPUT format a specific AI model reads and "
        "extracts text from most accurately and efficiently.\n\n"
        f"`best_format` MUST be one of these formats this tool can produce: {producible}.\n"
        f"`acceptable_formats` may use any of: {every} "
        "(other formats that work well or comparably for this model).\n\n"
        "Base your answer on how the named model ingests documents: e.g. multimodal "
        "models that read page images may do best with PDF; text-only models usually "
        "do best with Markdown or plain text; some are tuned for HTML. If you are not "
        "sure the model has any special preference, prefer Markdown and say so, with a "
        "lower confidence.\n\n"
        "Respond with ONE JSON object and nothing else, using this exact shape:\n"
        "{\n"
        '  "best_format": "<one producible format id>",\n'
        '  "acceptable_formats": ["<format id>", ...],\n'
        '  "reasoning": "<1-3 sentences citing what you know about this model>",\n'
        '  "confidence": <number 0..1>\n'
        "}"
    )


def _claude_researcher(model_name: str) -> dict | None:
    if not config.ANTHROPIC_API_KEY:
        return None
    try:
        import anthropic  # type: ignore
    except Exception:
        return None

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    tools = []
    used_web = False
    if config.ENABLE_WEB_SEARCH:
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 4}]
        used_web = True

    system = _research_instructions()
    user = (
        f'Which input document format does the AI model named "{model_name}" '
        "handle best for extracting text from large documents? "
        "Research it if helpful, then give your JSON verdict."
    )

    messages = [{"role": "user", "content": user}]
    final = None
    for _ in range(6):  # bounded loop for server-tool pause_turn
        try:
            resp = client.messages.create(
                model=config.RESEARCH_MODEL,
                max_tokens=2000,
                system=system,
                messages=messages,
                tools=tools or anthropic.NOT_GIVEN,
            )
        except Exception:
            # Web search may be unavailable on the key/tier — retry once without tools.
            if tools:
                tools = []
                used_web = False
                continue
            raise
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        final = resp
        break

    if final is None:
        return None

    text = "".join(b.text for b in final.content if getattr(b, "type", None) == "text")
    raw = _extract_json(text)
    if raw is None:
        return None
    raw["_source"] = "claude+web" if used_web else "claude"
    return raw


def _extract_json(text: str) -> dict | None:
    """Pull the last balanced JSON object out of a free-form response."""
    if not text:
        return None
    # Strip code fences if present.
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidates = list(fenced)
    # Also scan for raw braces, last one wins (the verdict is usually last).
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    candidates.append(text[start : i + 1])
    for cand in reversed(candidates):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict) and ("best_format" in obj or "bestFormat" in obj):
                if "bestFormat" in obj and "best_format" not in obj:
                    obj["best_format"] = obj["bestFormat"]
                return obj
        except Exception:
            continue
    return None
