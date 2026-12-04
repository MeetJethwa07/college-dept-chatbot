"""Evidence retrieval: local sections + website snapshot + optional semantic search."""
import json
import logging
import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger(__name__)
STOP = set("a an the is are was were of in on at to for from and or what who how where when which can i me my tell about please does do it its kjsit college".split())

def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]

def safe_source(source):
    parsed = urlparse(source)
    return parsed.scheme == "https" and parsed.netloc == "kjsit.somaiya.edu.in"

def local_documents():
    from rag.web_store import documents, notices
    docs = []
    for file in (ROOT/"dept_knowledge.txt", ROOT/"rag"/"faculty_notes.txt"):
        for section in re.split(r"\n\s*\n",file.read_text(encoding="utf-8")):
            if section.strip():
                docs.append((section.strip(),{"source":file.name}))
    for n in notices():
        docs.append((f"College notice: {n['title']} ({n['posted_on']})\n{n['description']}",{"source":"College noticeboard"}))
    managed = documents()
    docs.extend(managed)
    current = {meta["source"] for _, meta in managed}
    snapshot = ROOT / "rag" / "website_snapshot.json"
    if snapshot.exists():
        for item in json.loads(snapshot.read_text(encoding="utf-8")):
            if safe_source(item["source"]) and item["source"].split("?")[0].rstrip("/") not in current:
                docs.append((item["text"], {"source": item["source"]}))
    return docs

def lexical_rank(query, docs):
    terms = set(tokens(query))
    if not terms or not docs:
        return []
    counts = [Counter(tokens(doc)) for doc, _ in docs]
    avg = sum(map(lambda c: sum(c.values()), counts)) / len(counts) or 1
    idf = {t: math.log(1 + (len(counts) - sum(t in c for c in counts) + .5) /
                         (sum(t in c for c in counts) + .5)) for t in terms}
    ranked = []
    for (doc, meta), c in zip(docs, counts):
        score = sum(idf[t] * c[t] * 2.2 / (c[t] + 1.2 * (.25 + .75 * sum(c.values()) / avg))
                    for t in terms if c[t])
        coverage = len(terms & c.keys()) / len(terms)
        if score > 0:
            heading = set(tokens(doc.splitlines()[0])) if meta.get("source") == "dept_knowledge.txt" or meta.get("managed") else set()
            heading_bonus = 2.0 if heading and heading <= terms else 1.0
            official_bonus = 2.5 if meta.get("managed") and terms & heading else 1.0
            ranked.append((doc, meta, score * (.5 + coverage) * heading_bonus * official_bonus))
    return sorted(ranked, key=lambda item: item[2], reverse=True)

def retrieve(query, *, semantic=True, top_k=5):
    if not tokens(query):
        return []
    # Expand domain aliases before both ranking methods, preserving the original query.
    expanded = query.lower()
    aliases = [
        (r"\bhead of (?:the )?(?:college|institute)\b", "principal"),
        (r"\bhead of (?:the )?department\b", "HOD"),
        (r"\b(?:fees|tuition|fee)\b", "fee structure"),
        (r"\b(?:get admitted|join the college)\b", "admission process"),
    ]
    for pattern, synonym in aliases:
        if re.search(pattern, expanded):
            query += " " + synonym
    docs = local_documents()
    lexical = lexical_rank(query, docs)[:20]
    # Rank fusion uses rankings, not incompatible raw BM25/cosine scores.
    ranks = {}
    def add(items, weight):
        for index, (doc, meta, _) in enumerate(items):
            key = (doc.strip(), meta.get("source", ""))
            if key not in ranks:
                ranks[key] = [doc, meta, 0.0]
            ranks[key][2] += weight / (10 + index)
    add(lexical, 1.0)
    if semantic:
        try:
            from rag.semantic import search
            add(search(query,docs),1.0)
        except Exception:
            LOG.warning("Semantic retrieval unavailable; using lexical evidence", exc_info=True)
    selected = []
    for doc, meta, score in sorted(ranks.values(), key=lambda x: x[2], reverse=True):
        if len(doc.strip()) < 25:
            continue
        words = set(tokens(doc))
        if any(len(words & other) / max(1, len(words | other)) > .85 for _, _, _, other in selected):
            continue
        selected.append((doc, meta, score, words))
        if len(selected) == top_k:
            break
    return [(doc, meta, score) for doc, meta, score, _ in selected]

def format_context(results, max_chars_per_chunk=1800):
    return "\n\n".join(f"[E{i}] {meta.get('source', 'local')}\n{doc[:max_chars_per_chunk]}"
                       for i, (doc, meta, _) in enumerate(results, 1))

def source_urls(results, evidence_ids=None):
    return list(dict.fromkeys(meta.get("source", "") for i, (_, meta, _) in enumerate(results, 1)
                             if (evidence_ids is None or i in evidence_ids)
                             and safe_source(meta.get("source", ""))))

def retrieve_as_context(query, max_chars_per_chunk=1800):
    return format_context(retrieve(query), max_chars_per_chunk)

def retrieve_source_urls(query):
    return source_urls(retrieve(query))
