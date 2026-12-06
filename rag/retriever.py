"""Rank official website passages and admin notices for a standalone college question."""
import logging
import math
import re
from collections import Counter
from urllib.parse import urlparse

LOG = logging.getLogger(__name__)
STOP = set("a an the is are was were of in on at to for from and or what who how where when which can i me my tell about please does do it its kjsit college".split())

def tokens(text):
    return [w[:-1] if len(w) >= 4 and w.endswith("s") and not w.endswith(("ss","us","is")) else w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]

def safe_source(source):
    parsed = urlparse(source)
    return parsed.scheme == "https" and parsed.netloc == "kjsit.somaiya.edu.in"

def local_documents():
    from rag.web_store import documents, notices
    docs = [(body, meta) for body, meta in documents() if safe_source(meta["source"])]
    for n in notices():
        docs.append((f"College notice: {n['title']} ({n['posted_on']})\n{n['description']}",{"source":"College noticeboard"}))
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
            # The scraper repeats the page title on every chunk. Only the local
            # section heading identifies the subject of this particular passage.
            heading = doc.splitlines()[0].rsplit(" | ", 1)[-1]
            heading_score = sum(idf[t] for t in terms.intersection(tokens(heading)))
            ranked.append((doc, meta, (score + 4 * heading_score) * (.5 + coverage)))
    return sorted(ranked, key=lambda item: item[2], reverse=True)

def retrieve(query, *, semantic=True, top_k=5):
    if not tokens(query):
        return []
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
    add(lexical, 2.0)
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
