# KJSIT retrieval-augmented chatbot

Flask passes each valid chat turn and recent conversation to Groq. The interpretation call answers general questions and small talk directly, resolves follow-ups, and rewrites college questions for retrieval. Only the college intent searches the corpus. BM25-style ranking and a cached latent semantic index select up to five passages. Groq uses evidence IDs for grounded answers or labels general guidance when evidence is insufficient. The server validates source IDs. If inference fails, the widget shows a service message.

## Running

Install requirements and set FLASK_SECRET_KEY, GROQ_API_KEY and ADMIN_PASSWORD. Run `python app.py`. Run `python -m unittest discover -s tests` for regression tests. GET /health checks the server. POST /health/groq accepts a bearer token configured via GROQ_DIAGNOSTIC_TOKEN and makes a small inference request.

## Knowledge refresh

Run `python -m scraper.ingest --max-pages 100`. The crawler follows official English HTML pages and reads text present in the HTML, including hidden tabs. It stages the new corpus, removes duplicate passages and publishes rag/pages.json atomically after coverage checks. Only that corpus and admin notices feed retrieval. PDF contents and JavaScript-only data are outside crawl coverage. Preserve rag/notices.json for admin edits. Commit the refreshed pages for deployment or use persistent storage for production refreshes.
