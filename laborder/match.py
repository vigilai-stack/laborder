"""Match a messy test name to the rate card with SIE embeddings + SIE reranking, with a confidence."""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path
import numpy as np
from . import sie

DATA = Path(__file__).resolve().parents[1] / "data"
ALIAS_HIT = 0.955
CONFIDENT, MARGIN, FLOOR = 0.60, 0.05, 0.45  # tuned on the rate card: correct pairs rerank >= 0.36, wrong <= 0.07


@lru_cache(maxsize=1)
def rate_card():
    return json.loads((DATA / "rate_card.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _index():
    rc = rate_card(); docs, owner = [], []
    for i, t in enumerate(rc):
        for a in [t["name"], *t["aliases"]]:
            docs.append(a); owner.append(i)
    return docs, np.array(owner), sie.embed(docs, is_query=False)


def match_test(mention: str) -> dict:
    rc = rate_card(); docs, owner, vecs = _index()
    q = sie.embed([mention], is_query=True)[0]
    sims = vecs @ q
    best = {}
    for s, o, d in zip(sims, owner, docs):
        if s > best.get(int(o), (-1, ""))[0]:
            best[int(o)] = (float(s), d)
    top = sorted(best.items(), key=lambda kv: -kv[1][0])[:5]
    rr = sie.rerank(mention, [f"{rc[i]['name']} ({', '.join(rc[i]['aliases'])})" for i, _ in top])
    cands = []
    for (i, (s, alias)), r in zip(top, rr):
        cands.append({"code": rc[i]["code"], "name": rc[i]["name"], "price": rc[i]["price"],
                      "best_alias": alias, "embed_cosine": round(s, 3), "rerank_score": round(float(r), 3),
                      "confidence": round(0.5 * s + 0.5 * float(r), 3)})
    cands.sort(key=lambda c: -c["confidence"])
    margin = cands[0]["confidence"] - cands[1]["confidence"]
    c0 = cands[0]["confidence"]
    # alias hit: the mention is (near) word-for-word one of the lab's own aliases for this test
    cos_sorted = sorted((c["embed_cosine"] for c in cands), reverse=True)
    alias_hit = (cands[0]["embed_cosine"] >= ALIAS_HIT and cands[0]["embed_cosine"] == cos_sorted[0]
                 and cos_sorted[0] - cos_sorted[1] >= 0.03 and cands[0]["rerank_score"] >= 0.15)
    if alias_hit:
        cands[0]["note"] = f"alias hit on '{cands[0]['best_alias']}'"
    status = "matched" if (c0 >= CONFIDENT and margin >= MARGIN) or alias_hit else ("unclear" if c0 >= FLOOR else "no_match")
    return {"mention": mention, "status": status, "margin": round(margin, 3),
            "chosen": cands[0] if status == "matched" else None, "candidates": cands[:3]}
