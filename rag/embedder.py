"""Lazy embedding model: structured requests never load Torch."""
import os
from functools import lru_cache

@lru_cache(maxsize=1)
def model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("all-mpnet-base-v2", local_files_only=os.getenv("RAG_ALLOW_MODEL_DOWNLOAD", "0") != "1")

def get_embedding(text):
    return model().encode(text, normalize_embeddings=True).tolist()
