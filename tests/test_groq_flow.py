"""Exercise routing and provider failures through the public Flask endpoints."""
import json
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import groq
import httpx

from app import app


def completion(payload):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return NS(id="chat-test", usage=NS(prompt_tokens=11, completion_tokens=5, total_tokens=16),
              choices=[NS(message=NS(content=content))])


class GroqFlow(unittest.TestCase):
    def setUp(self):
        self.browser = app.test_client()

    def test_general_social_creator(self):
        for question, intent, result, expected in [
            ("what is python","general","Python is a programming language.","Python"),
            ("what is 25 multiplied by 15","general","375","375"),
            ("yoo","social","Hey!","Hey!"),
            ("who developed you","creator","creator","Meet Jethwa"),
        ]:
            with self.subTest(question=question), patch("app.groq_client") as client, patch("backend.chat.retrieve") as search:
                client.chat.completions.create.return_value = completion({"route":intent,"query":result})
                response = self.browser.post("/chat",json={"message":question})
                self.assertIn(expected,response.json["reply"])
                client.chat.completions.create.assert_called_once()
                search.assert_not_called()

    def test_groq_failures(self):
        request = httpx.Request("POST","https://example.test")
        for err in [
            groq.AuthenticationError("secret error",response=httpx.Response(401,request=request),body=None),
            groq.RateLimitError("secret error",response=httpx.Response(429,request=request),body=None),
            groq.APITimeoutError(request=request), None
        ]:
            with self.subTest(error=type(err).__name__), patch("app.groq_client") as client, patch("backend.chat.retrieve",return_value=[]), self.assertLogs("buddy.llm","INFO") as logs:
                client.chat.completions.create.side_effect = err
                client.chat.completions.create.return_value = completion("broken JSON")
                response = self.browser.post("/chat",json={"message":"who is prinicipal"})
                self.assertIn("unavailable",response.json["reply"])
                client.chat.completions.create.assert_called_once()
                records = [json.loads(line.split("buddy.llm:",1)[1]) for line in logs.output]
                self.assertEqual(records[0]["status"],"api_failure" if err else "invalid_response")
                self.assertTrue(records[-1]["fallback"])
                self.assertEqual(records[-1]["request_id"],response.headers["X-Request-ID"])
                self.assertNotIn("secret error",str(records))

    def test_probe(self):
        with patch.dict(os.environ,GROQ_DIAGNOSTIC_TOKEN="test"), patch("app.next_probe",0), patch("app.groq_client") as client:
            self.assertEqual(self.browser.post("/health/groq").status_code,403)
            client.chat.completions.create.assert_not_called()
            client.chat.completions.create.return_value = completion({"ok":True})
            headers = {"Authorization":"Bearer test"}
            result = self.browser.post("/health/groq",headers=headers)
            self.assertEqual(result.json["total_tokens"],16)
            self.assertTrue(result.json["usage_verified"])
            self.assertEqual(self.browser.post("/health/groq",headers=headers).status_code,429)
            client.chat.completions.create.assert_called_once()

    def test_missing_key(self):
        with patch.dict(os.environ,GROQ_API_KEY=""), patch("app.groq_client",None), self.assertLogs("buddy.llm","INFO") as logs:
            response = self.browser.post("/chat",json={"message":"yo"})
            self.assertIn("missing_key",str(logs.output))
            self.assertIn("unavailable",response.json["reply"])
