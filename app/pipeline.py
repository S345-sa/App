"""Decision logic: detect → research → (maybe) convert.

This is where the app earns its keep. If the uploaded file is *already* in the
format the user's model handles best, it says so and converts nothing — no time,
tokens, or energy wasted on a pointless transformation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import conversion, detection, formats, model_research


# Decision codes (stable, machine-readable). The UI maps these to localized text.
ALREADY_OPTIMAL = "already_optimal"        # source == best format
ALREADY_SUITABLE = "already_suitable"      # source is among acceptable formats (not the single best)
CONVERTED = "converted"                    # converted to the best format
CONVERTED_OVERRIDE = "converted_override"  # converted to a user-requested target
UNSUPPORTED_SOURCE = "unsupported_source"  # we can't read this source format


@dataclass
class AnalysisResult:
    decision: str
    detected_format: str
    detected_label: str
    detection_confidence: float
    detection_method: str
    model_name: str
    best_format: str
    best_format_label: str
    acceptable_formats: list[str]
    research_reasoning: str
    research_confidence: float
    research_source: str
    researched: bool
    target_format: str | None = None
    conversion_needed: bool = False
    message: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        return d


def analyze(
    data: bytes,
    filename: str | None,
    model_name: str,
    *,
    target_override: str | None = None,
    researcher=None,
) -> tuple[AnalysisResult, model_research.ModelFormatProfile]:
    """Decide what (if anything) needs to happen. Does NOT perform conversion."""
    det = detection.detect(data, filename)
    profile = model_research.research(model_name, researcher=researcher)

    src = det.format_id
    best = profile.best_format
    src_label = formats.label(src)

    # An explicit target wins, but only if it is something we can produce.
    override = formats.normalize(target_override) if target_override else None
    if override and formats.spec(override) and formats.spec(override).can_target:
        target = override
        if src == target:
            decision, needed = ALREADY_OPTIMAL, False
            msg = f"Your file is already {formats.label(target)} — the format you asked for. No conversion needed."
        else:
            decision, needed = CONVERTED_OVERRIDE, True
            msg = f"Converting from {src_label} to {formats.label(target)} as requested."
        result = _result(det, profile, decision, target, needed, msg)
        return result, profile

    # Can we even read this source?
    src_spec = formats.spec(src)
    if src_spec is None or not src_spec.can_source:
        result = _result(
            det, profile, UNSUPPORTED_SOURCE, None, False,
            f"This file looks like {src_label}, which this app can't read yet.",
        )
        return result, profile

    # The core short-circuit: file already matches the model's best format.
    if src == best:
        msg = (
            f"No conversion needed — your file is already {src_label}, "
            f"the best format for \"{model_name}\". You're good to go."
        )
        return _result(det, profile, ALREADY_OPTIMAL, src, False, msg), profile

    # File is among the formats this model handles well, just not the single best.
    if src in profile.acceptable_formats:
        msg = (
            f"Your {src_label} file already works well with \"{model_name}\". "
            f"{formats.label(best)} may be marginally better — convert only if you want the extra edge."
        )
        return _result(det, profile, ALREADY_SUITABLE, best, False, msg), profile

    # Conversion is worthwhile.
    msg = (
        f"\"{model_name}\" handles {formats.label(best)} best, but your file is "
        f"{src_label}. Converting to {formats.label(best)}."
    )
    return _result(det, profile, CONVERTED, best, True, msg), profile


def run(
    data: bytes,
    filename: str | None,
    model_name: str,
    *,
    target_override: str | None = None,
    researcher=None,
) -> tuple[AnalysisResult, conversion.ConversionResult | None, model_research.ModelFormatProfile]:
    """Full pipeline: analyze and, when warranted, convert."""
    result, profile = analyze(
        data, filename, model_name,
        target_override=target_override, researcher=researcher,
    )

    converted: conversion.ConversionResult | None = None
    if result.conversion_needed and result.target_format:
        try:
            converted = conversion.convert(data, result.detected_format, result.target_format)
            if converted.notes:
                result.notes.extend(converted.notes)
            if converted.pages is not None:
                result.notes.append(f"Document had {converted.pages} page(s).")
        except conversion.ConversionError as exc:
            result.message = f"Conversion failed: {exc}"
            result.notes.append(str(exc))
            result.conversion_needed = False
            result.decision = UNSUPPORTED_SOURCE
    return result, converted, profile


def _result(det, profile, decision, target, needed, message) -> AnalysisResult:
    return AnalysisResult(
        decision=decision,
        detected_format=det.format_id,
        detected_label=formats.label(det.format_id),
        detection_confidence=round(det.confidence, 3),
        detection_method=det.method,
        model_name=profile.model_name,
        best_format=profile.best_format,
        best_format_label=formats.label(profile.best_format),
        acceptable_formats=profile.acceptable_formats,
        research_reasoning=profile.reasoning,
        research_confidence=round(profile.confidence, 3),
        research_source=profile.source,
        researched=profile.researched,
        target_format=target,
        conversion_needed=needed,
        message=message,
        notes=[],
    )
