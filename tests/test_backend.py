import os
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from backend.chat import answer

from rag.retriever import retrieve, source_urls, format_context

class BackendTests(unittest.TestCase):
    def test_every_factual_question_retrieves(self):
        for query in ["Who is SS?", "Monday timetable", "What clubs can I join?"]:
            with patch("backend.chat.retrieve",return_value=[]) as search:
                answer(query, plan=("knowledge",query))
                search.assert_called_once()

    def test_social(self):
        with patch("backend.chat.retrieve") as search:
            self.assertIn("Buddy",answer("hello", plan=("social","Hello from Buddy"))[0])
            search.assert_not_called()

    def test_retrieval(self):
        docs = [("Principal of the institute. Faculty and academic leadership.",
                 {"source":"https://kjsit.somaiya.edu.in/en/principal-words"})]
        with patch("rag.retriever.local_documents",return_value=docs):
            self.assertEqual(retrieve("Who is the principal?", semantic=False)[0][0],docs[0][0])

    def test_repeated_fee_questions_retrieve_the_actual_table(self):
        for query in ("what os the fee structure", "what is the fee structure",
                      "What is the fee structure at KJSIT for academic year 2026-27?"):
            passages = retrieve(query)
            self.assertTrue(any("first-year" in meta["source"] and "Tuition Fee" in doc
                                for doc, meta, _ in passages), query)

    def test_sources_are_same_evidence(self):
        docs = [("One", {"source":"https://kjsit.somaiya.edu.in/en/one"}, .9),
                ("Two", {"source":"https://kjsit.somaiya.edu.in/en/two"}, .8),
                ("Three", {"source":"dept_knowledge.txt"}, .7)]
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"reply":"Based on two","evidence_ids":[2]}'))])
        with patch("backend.chat.retrieve", return_value=docs) as retrieval:
            reply, sources = answer("How does admission work?", client=client, plan=("knowledge","How does admission work?"))
            self.assertEqual(sources, ["https://kjsit.somaiya.edu.in/en/two"])
            retrieval.assert_called_once()

    def test_multiple_chunks_same_source(self):
        docs = [("First", {"source":"dept_knowledge.txt"}, .9), ("Second", {"source":"dept_knowledge.txt"}, .8)]
        self.assertIn("Second", format_context(docs))
        self.assertEqual(source_urls(docs), [])

    def test_labelled_evidence_reference(self):
        url = "https://kjsit.somaiya.edu.in/en/admission"
        client = Mock()
        client.chat.completions.create.return_value.choices = [SimpleNamespace(
            message=SimpleNamespace(content='{"mode":"grounded","reply":"Apply online.","evidence_ids":["[E1]"]}'))]
        with patch("backend.chat.retrieve",return_value=[("Apply online.", {"source":url}, 1)]):
            self.assertEqual(answer("admission?",client=client,plan=("knowledge","admissions")), ("Apply online.",[url]))

    def test_invalid_evidence_ids(self):
        docs = [("Evidence", {"source":"https://kjsit.somaiya.edu.in/en/one"}, .9)]
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"reply":"Invented","evidence_ids":[99]}'))])
        with patch("backend.chat.retrieve", return_value=docs):
            reply, sources = answer("How does admission work?", client=client, plan=("knowledge","How does admission work?"))
            self.assertNotIn("Invented", reply)
            self.assertEqual(sources, [])

    def test_general_answer_for_empty_and_irrelevant_evidence(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"mode":"general","reply":"A stack uses last-in, first-out order.","evidence_ids":[]}'))])
        for hits in ([], [("College library hours", {"source":"https://kjsit.somaiya.edu.in/en/library"}, .4)]):
            with self.subTest(hits=hits), patch("backend.chat.retrieve",return_value=hits):
                reply, urls = answer("Explain a stack",client=client,plan=("knowledge","Explain a stack"))
                self.assertIn("General answer",reply)
                self.assertIn("last-in",reply)
                self.assertEqual(urls,[])

    def test_api(self):
        os.environ.setdefault("FLASK_SECRET_KEY", "test-only-secret")
        from app import app
        app.config["TESTING"] = True
        with app.test_client() as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.post("/chat", json={"message": 12}).status_code, 200)
            result = client.post("/chat", json={"message":"Who is SS?"}).get_json()
            self.assertTrue(result["reply"])
            self.assertEqual(set(result), {"reply", "sources"})

if __name__ == "__main__":
    unittest.main()
