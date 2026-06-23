from app import model_research


def fake(best="markdown", acceptable=None, conf=0.9):
    def _r(model_name):
        return {
            "best_format": best,
            "acceptable_formats": acceptable if acceptable is not None else ["markdown", "text"],
            "reasoning": "because reasons",
            "confidence": conf,
            "_source": "claude+web",
        }
    return _r


def test_research_uses_injected_researcher():
    p = model_research.research("some-model", researcher=fake("html"))
    assert p.best_format == "html"
    assert p.researched is True
    assert p.source == "claude+web"
    assert p.confidence == 0.9


def test_best_format_coerced_to_producible():
    # XML is not something we can produce -> should map to a producible format.
    p = model_research.research("xml-lover", researcher=fake("xml"))
    assert p.best_format in model_research._PRODUCIBLE
    assert p.best_format == "text"


def test_docx_best_coerced_to_markdown():
    p = model_research.research("docx-fan", researcher=fake("docx"))
    assert p.best_format == "markdown"


def test_heuristic_fallback_when_no_result():
    p = model_research.research("unknown", researcher=lambda m: None)
    assert p.researched is False
    assert p.source == "heuristic-fallback"
    assert p.best_format == "markdown"
    assert p.confidence < 0.5


def test_researcher_exception_falls_back():
    def boom(m):
        raise RuntimeError("network down")
    p = model_research.research("x", researcher=boom)
    assert p.researched is False
    assert p.best_format == "markdown"


def test_cache_roundtrip():
    calls = {"n": 0}

    def counting(m):
        calls["n"] += 1
        return {"best_format": "html", "acceptable_formats": ["html"], "confidence": 0.8}

    a = model_research.research("cached-model", researcher=counting)
    b = model_research.research("cached-model", researcher=counting)
    assert a.best_format == b.best_format == "html"
    assert calls["n"] == 1          # second call served from cache
    assert b.source == "cache"


def test_extract_json_picks_last_object():
    text = 'first {"x":1} then verdict {"best_format":"html","confidence":0.7}'
    obj = model_research._extract_json(text)
    assert obj["best_format"] == "html"


def test_extract_json_from_code_fence():
    text = '```json\n{"best_format": "pdf", "confidence": 0.6}\n```'
    obj = model_research._extract_json(text)
    assert obj["best_format"] == "pdf"
