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
