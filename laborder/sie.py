"""Thin wrapper around the SIE SDK (adapted from the author's earlier Saathi prototype).

Every model call in the agent goes through here so that:
* the model ids live in one place (MODELS),
* each call is logged (model, task, latency) for the audit trail,
* responses can be cached on disk (data/sie_cache/) so a demo can be replayed offline.
  LABORDER_SIE_MODE=live forces fresh calls; =replay never calls the server.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np

SIE_URL = os.environ.get("SIE_BASE_URL", "http://127.0.0.1:8080")          # embeddings + reranking
SIE_URL2 = os.environ.get("SIE_BASE_URL_2", "http://127.0.0.1:8081")        # extraction, guard, OCR, ASR
MODE = os.environ.get("LABORDER_SIE_MODE", "cache")  # cache | live | replay
CACHE = Path(__file__).resolve().parents[1] / "data" / "sie_cache"
CACHE.mkdir(parents=True, exist_ok=True)

MODELS = {
    "embed": "intfloat/multilingual-e5-small",              # multilingual dense embeddings
    "rerank": "jinaai/jina-reranker-v2-base-multilingual",  # multilingual cross-encoder reranker
    "ner": "urchade/gliner_multi-v2.1",                     # multilingual zero-shot entity extraction
    "guard": "knowledgator/opir-edge-multilang-v1.0",       # multilingual zero-shot policy classifier (outbound guard)
    "ocr": "microsoft/Florence-2-base",                     # image -> text (OCR task)
    "asr": "openai/whisper-large-v3-turbo",                 # voice note -> text
}

CALL_LOG: list[dict] = []
_clients: dict = {}


def client(url: str = SIE_URL):
    if url not in _clients:
        from sie_sdk import SIEClient

        _clients[url] = SIEClient(url, timeout_s=900)
    return _clients[url]


def _key(*parts) -> Path:
    h = hashlib.sha256(json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()[:24]
    return CACHE / f"{h}.json"


def _np(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(type(o))


def _cached(task: str, model: str, payload, fn):
    path = _key(task, model, payload)
    t0 = time.time()
    if MODE in ("cache", "replay") and path.exists():
        out = json.loads(path.read_text())
        CALL_LOG.append({"task": task, "model": model, "source": "cache", "ms": int((time.time() - t0) * 1000)})
        return out
    if MODE == "replay":
        raise RuntimeError(f"replay mode and no cached SIE response for {task}/{model}")
    out = fn()
    path.write_text(json.dumps(out, default=_np, ensure_ascii=False))
    CALL_LOG.append({"task": task, "model": model, "source": "live", "ms": int((time.time() - t0) * 1000)})
    return json.loads(path.read_text())


def embed(texts: list[str], is_query: bool) -> np.ndarray:
    from sie_sdk.types import Item

    def call():
        res = client().encode(MODELS["embed"], [Item(text=t) for t in texts], is_query=is_query)
        return [np.asarray(r["dense"]).tolist() for r in res]

    return np.array(_cached("encode", MODELS["embed"], [texts, is_query], call), dtype=np.float32)


def rerank(query: str, docs: list[str]) -> list[float]:
    from sie_sdk.types import Item

    def call():
        res = client().score(MODELS["rerank"], Item(text=query), [Item(text=d) for d in docs])
        by_id = {s["item_id"]: float(s["score"]) for s in res["scores"]}
        return [by_id[f"item-{i}"] for i in range(len(docs))]

    return _cached("score", MODELS["rerank"], [query, docs], call)


def entities(text: str, labels: list[str]) -> list[dict]:
    from sie_sdk.types import Item

    def call():
        r = client(SIE_URL2).extract(MODELS["ner"], Item(text=text), labels=labels)
        return [{k: e[k] for k in ("text", "label", "score", "start", "end")} for e in r["entities"]]

    return _cached("extract", MODELS["ner"], [text, labels], call)


def classify(texts: list[str], labels: list[str], model_key: str = "guard") -> list[dict]:
    from sie_sdk.types import Item

    def call():
        res = client(SIE_URL2).extract(MODELS[model_key], [Item(text=t) for t in texts], labels=labels)
        return [{c["label"]: float(c["score"]) for c in r["classifications"]} for r in res]

    return _cached("classify", MODELS[model_key], [texts, labels], call)


def ocr(image_path: str) -> list[str]:
    from sie_sdk.types import Item

    digest = hashlib.sha256(Path(image_path).read_bytes()).hexdigest()

    def call():
        r = client(SIE_URL2).extract(MODELS["ocr"], Item(images=[image_path]), options={"task": "<OCR_WITH_REGION>"})
        return [e["text"] for e in r["entities"]]

    return _cached("ocr", MODELS["ocr"], [digest], call)


def transcribe(audio_path: str) -> str:
    from sie_sdk.types import Item

    digest = hashlib.sha256(Path(audio_path).read_bytes()).hexdigest()

    def call():
        r = client(SIE_URL2).extract(MODELS["asr"], Item(audio=audio_path), options={"language": "hi"})
        return " ".join(e["text"] for e in r["entities"])

    return _cached("transcribe", MODELS["asr"], [digest], call)
