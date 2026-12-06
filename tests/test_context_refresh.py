import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace
from backend.chat import answer
from rag.web_store import save_page, documents
from scraper.ingest import extract

class ContextAndRefresh(unittest.TestCase):
    def test_reference_in_previous_answer(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=json.dumps({"route":"knowledge","query":"email of Swati Shinde"})))])
        history = [{"question":"Who teaches OCN lectures?","answer":"Swati Shinde"}]
        from backend.interpret import interpret
        kind,query = interpret("How can I reach her?",history[0]["question"],history,client)
        self.assertEqual((kind,query),("knowledge","email of Swati Shinde"))
        payload = client.chat.completions.create.call_args.kwargs["messages"][-1]["content"]
        self.assertIn("Swati Shinde",payload)

    def test_ambiguous_reference(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"route":"clarify","query":"Which instructor do you mean?"}'))])
        self.assertEqual(answer("Where is their cabin?",previous="Who works here?",client=client)[0],"Which instructor do you mean?")

    def test_misspelled_first_turn_and_source_followup(self):
        import os
        os.environ.setdefault("FLASK_SECRET_KEY", "test-only-secret")
        from app import app
        llm = Mock()
        def completion(value):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(value)))])
        llm.chat.completions.create.side_effect = [
            completion({"route":"knowledge","query":"What is the admission process?"}),
            completion({"reply":"**Admission**\n1. Apply online.","evidence_ids":[1]}),
            completion({"route":"sources","query":"Sources for the previous reply"}),
        ]
        url = "https://kjsit.somaiya.edu.in/en/admission"
        with app.test_client() as browser, patch("app.groq_client",llm), patch("backend.chat.retrieve",return_value=[
            ("Apply online.",{"source":url},1.0)]) as search:
            reply = browser.post("/chat",json={"message":"wht is admision proces?"}).get_json()
            self.assertEqual(search.call_args.args[0],"What is the admission process?")
            self.assertEqual(reply["sources"],[url])
            followup = browser.post("/chat",json={"message":"sorces pls?"}).get_json()
            self.assertEqual(followup["sources"],[url])
            self.assertEqual(llm.chat.completions.create.call_count,3)

    def test_real_retrieval_with_provider_unavailable(self):
        import os
        os.environ.setdefault("FLASK_SECRET_KEY", "test-only-secret")
        from app import app
        with app.test_client() as browser, patch("app.groq_client",None):
            data = browser.post("/chat",json={"message":"wht is admission process"}).get_json()
            self.assertIn("Apply Now",data["reply"])
            self.assertIn("\n- ",data["reply"])
            self.assertTrue(any("/admission/" in url for url in data["sources"]))

    def test_refresh_replaces_only_successful_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"pages.db"
            save_page("a",["old"],path)
            save_page("b",["keep"],path)
            self.assertFalse(save_page("b",[],path))
            self.assertTrue(save_page("a",["new","new"],path))
            self.assertFalse(save_page("a",["new"],path))
            self.assertEqual([d for d,_ in documents(path)],["new","keep"])

    def test_links_and_hidden_tab(self):
        body = "<body><nav><a href='/en/library'>Library</a></nav><main><h2>Eligibility</h2><div hidden><p>Diploma holders</p></div></main></body>"
        blocks,links = extract(body,"https://kjsit.somaiya.edu.in/en/")
        self.assertIn("Diploma holders",blocks[0])
        self.assertNotIn("Library",blocks[0])
        self.assertIn("https://kjsit.somaiya.edu.in/en/library",links)
