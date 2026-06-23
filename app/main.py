"""FastAPI application: upload a document + name a model, get a verdict.

Endpoints
---------
GET  /                      -> the web UI
GET  /api/health            -> liveness + capability flags
GET  /api/formats           -> supported source/target formats
GET  /api/model-format      -> research a model's best input format (cached)
POST /api/analyze           -> detect + research, no conversion
POST /api/convert           -> full pipeline; stages a download when converted
GET  /api/download/{id}     -> fetch a staged converted file
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, config, conversion, formats, model_research, pipeline

_FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    config.ensure_dirs()
    yield


app = FastAPI(title="Document → AI-friendly converter", version=__version__, lifespan=_lifespan)


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #

@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "research": {
            "live": bool(config.ANTHROPIC_API_KEY),
            "model": config.RESEARCH_MODEL,
            "web_search": config.ENABLE_WEB_SEARCH and bool(config.ANTHROPIC_API_KEY),
        },
    }


@app.get("/api/formats")
def list_formats() -> dict:
    return {
        "sources": [
            {"id": f.id, "label": f.label, "extensions": list(f.extensions)}
            for f in formats.FORMATS.values() if f.can_source
        ],
        "targets": [
            {"id": f.id, "label": f.label, "extensions": list(f.extensions)}
            for f in formats.FORMATS.values() if f.can_target
        ],
    }


@app.get("/api/model-format")
def model_format(model: str = Query(..., min_length=1)) -> dict:
    profile = model_research.research(model)
    return profile.to_dict()


def _read_upload(file: UploadFile) -> bytes:
    data = file.file.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
        )
    return data


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(...),
    model: str = Form(...),
    target: str | None = Form(None),
) -> dict:
    data = _read_upload(file)
    result, _ = pipeline.analyze(data, file.filename, model, target_override=target)
    return result.to_dict()


@app.post("/api/convert")
async def convert(
    file: UploadFile = File(...),
    model: str = Form(...),
    target: str | None = Form(None),
) -> dict:
    data = _read_upload(file)
    result, converted, _ = pipeline.run(data, file.filename, model, target_override=target)

    payload = result.to_dict()
    if converted is not None:
        token = _stage_download(converted, file.filename)
        payload["download"] = {
            "id": token,
            "url": f"/api/download/{token}",
            "media_type": converted.media_type,
            "size_bytes": len(converted.data),
            "filename": _out_filename(file.filename, converted.suggested_extension),
        }
    return payload


@app.get("/api/download/{token}")
def download(token: str) -> Response:
    safe = uuid.UUID(token)  # rejects path traversal / junk tokens
    meta_path = config.DOWNLOAD_DIR / f"{safe}.json"
    data_path = config.DOWNLOAD_DIR / f"{safe}.bin"
    if not meta_path.exists() or not data_path.exists():
        raise HTTPException(status_code=404, detail="Download not found or expired.")
    meta = json.loads(meta_path.read_text("utf-8"))
    return FileResponse(
        path=str(data_path),
        media_type=meta.get("media_type", "application/octet-stream"),
        filename=meta.get("filename", "converted"),
    )


# --------------------------------------------------------------------------- #
# Download staging
# --------------------------------------------------------------------------- #

def _stage_download(converted: conversion.ConversionResult, original_name: str | None) -> str:
    config.ensure_dirs()
    token = str(uuid.uuid4())
    (config.DOWNLOAD_DIR / f"{token}.bin").write_bytes(converted.data)
    meta = {
        "media_type": converted.media_type,
        "filename": _out_filename(original_name, converted.suggested_extension),
    }
    (config.DOWNLOAD_DIR / f"{token}.json").write_text(json.dumps(meta), "utf-8")
    return token


def _out_filename(original_name: str | None, ext: str) -> str:
    base = "converted"
    if original_name:
        base = os.path.splitext(os.path.basename(original_name))[0] or "converted"
    return f"{base}{ext}"


# --------------------------------------------------------------------------- #
# Frontend (mounted last so /api/* wins)
# --------------------------------------------------------------------------- #

@app.get("/")
def index() -> Response:
    idx = _FRONTEND / "index.html"
    if idx.exists():
        return FileResponse(str(idx))
    return JSONResponse({"detail": "frontend not found"}, status_code=404)


if _FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(_FRONTEND)), name="static")
