from app import pipeline


def researcher(best, acceptable):
    return lambda m: {
        "best_format": best,
        "acceptable_formats": acceptable,
        "reasoning": "test",
        "confidence": 0.9,
    }


def test_already_optimal_skips_conversion():
    result, converted, _ = pipeline.run(
        b"# Hello\n\nworld", "doc.md", "model-x",
        researcher=researcher("markdown", ["markdown", "text"]),
    )
    assert result.decision == pipeline.ALREADY_OPTIMAL
    assert result.conversion_needed is False
    assert converted is None
    assert "no conversion" in result.message.lower()


def test_already_suitable_when_in_acceptable():
    result, converted, _ = pipeline.run(
        b"plain prose here", "doc.txt", "model-x",
        researcher=researcher("markdown", ["markdown", "text", "html"]),
    )
    assert result.decision == pipeline.ALREADY_SUITABLE
    assert result.conversion_needed is False
    assert converted is None


def test_conversion_when_mismatch():
    result, converted, _ = pipeline.run(
        b"<h1>Hi</h1><p>there</p>", "page.html", "model-x",
        researcher=researcher("markdown", ["markdown"]),
    )
    assert result.decision == pipeline.CONVERTED
    assert result.conversion_needed is True
    assert converted is not None
    assert converted.target_format == "markdown"
    assert "Hi" in converted.data.decode("utf-8")


def test_target_override_forces_conversion():
    result, converted, _ = pipeline.run(
        b"# already md", "doc.md", "model-x",
        target_override="html",
        researcher=researcher("markdown", ["markdown"]),
    )
    assert result.decision == pipeline.CONVERTED_OVERRIDE
    assert converted is not None
    assert converted.target_format == "html"


def test_target_override_matching_source_is_optimal():
    result, converted, _ = pipeline.run(
        b"# already md", "doc.md", "model-x",
        target_override="markdown",
        researcher=researcher("html", ["html"]),
    )
    assert result.decision == pipeline.ALREADY_OPTIMAL
    assert converted is None


def test_detected_format_reported():
    result, _, _ = pipeline.run(
        b'{"k": 1}', "data.json", "model-x",
        researcher=researcher("markdown", ["markdown"]),
    )
    assert result.detected_format == "json"
    assert result.best_format == "markdown"
