# KJSIT retrieval-augmented chatbot

Flask receives a question and recent turns. Groq can resolve follow-up references into a standalone search question. Every factual request searches the same corpus. BM25-style lexical scoring and a cached latent semantic index (TF-IDF with truncated SVD) rank passages. Reciprocal rank fusion combines the lists. Groq receives up to five passages and returns an answer with evidence identifiers. The server validates identifiers and returns the corresponding official URLs. Local department notes and admin notices do not have public URLs. Without Groq, the backend can display a matching excerpt or say it lacks evidence.

## Running

Install requirements and set FLASK_SECRET_KEY, GROQ_API_KEY and ADMIN_PASSWORD in the environment. Run python app.py. Use python -m unittest discover -s tests for the regression suite.

## Knowledge refresh

Run python -m scraper.ingest --max-pages 80. scraper/scraper.py discovers same-site English HTML, extracts heading-labelled passages and writes updated pages to rag/pages.json. Failed fetches preserve the previous copy. Refreshed URLs supersede their passages in rag/website_snapshot.json. Keep both these files and rag/notices.json on persistent storage when site refreshes or admin edits must survive redeployment. The crawler reads HTML, including hidden tabs present in the response. JavaScript-only panels and PDF contents are outside its coverage.

Local notes are in dept_knowledge.txt and rag/faculty_notes.txt. Review them periodically for accuracy. The semantic index rebuilds when the corpus changes. RAG_SEMANTIC=0 enables lexical-only retrieval. The former SQL databases, Chroma index and historical setup scripts are outside the active application and ingestion paths. No timetable lookup is performed.
