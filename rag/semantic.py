"""A compact latent semantic index fitted on the local college passages."""
from functools import lru_cache
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

@lru_cache(maxsize=1)
def build(texts):
    encoder = TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True,stop_words="english")
    matrix = encoder.fit_transform(texts)
    dimensions = min(64, matrix.shape[0]-1, matrix.shape[1]-1)
    reducer = None
    if dimensions >= 2:
        reducer = TruncatedSVD(n_components=dimensions,random_state=7)
        with threadpool_limits(limits=1):
            matrix = reducer.fit_transform(matrix)
    return encoder,reducer,normalize(matrix)

def search(query,docs,limit=20):
    if not docs:
        return []
    encoder,reducer,vectors = build(tuple(text for text,_ in docs))
    projected = encoder.transform([query])
    if not projected.nnz:
        return []
    if reducer is not None:
        projected = reducer.transform(projected)
    scores = vectors @ normalize(projected).T
    scores = np.asarray(scores.toarray() if hasattr(scores,"toarray") else scores).ravel()
    return [(*docs[i],float(scores[i])) for i in np.argsort(-scores)[:limit] if scores[i] >= .27]
