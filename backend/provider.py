"""Groq telemetry. Only allowlisted metadata reaches the application logs."""
import json
import logging
import os
import time
import uuid
from contextlib import contextmanager

from flask import g, has_request_context
from groq import Groq

LOG = logging.getLogger("buddy.llm")
LOG.setLevel(logging.INFO)
if not LOG.handlers:
    LOG.addHandler(logging.StreamHandler())
LOG.propagate = False


def state():
    if has_request_context():
        if not hasattr(g, "llm_trace"):
            g.llm_trace = {"request_id": uuid.uuid4().hex, "documents": 0, "fallback": False}
        return g.llm_trace
    return {}


def event(name, **fields):
    LOG.info(json.dumps({"event": name, **state(), **fields}))


def model():
    return os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b"


def make_client(key):
    if not key:
        return None
    try:
        return Groq(api_key=key.strip(), timeout=18, max_retries=0)
    except Exception as exc:
        event("groq_init", status="client_configuration_error", error_type=type(exc).__name__)
        return None


@contextmanager
def completion(client, stage, messages, limit):
    start = time.monotonic()
    fields = dict(stage=stage, model=model(), response_id=None, input_tokens=None,
                  output_tokens=None, total_tokens=None)
    status = "api_failure"
    try:
        if client is None:
            status = "client_unavailable" if os.getenv("GROQ_API_KEY", "").strip() else "missing_key"
            raise RuntimeError(status)
        options = {"reasoning_effort": "low"} if model().startswith("openai/gpt-oss-") else {}
        response = client.chat.completions.create(model=model(), messages=messages,
            response_format={"type":"json_object"}, temperature=0, max_completion_tokens=limit, **options)
        status = "invalid_response"
        rid = getattr(response, "id", None)
        fields["response_id"] = rid if isinstance(rid, str) else None
        usage = getattr(response, "usage", None)
        for field, attr in (("input_tokens","prompt_tokens"),("output_tokens","completion_tokens"),("total_tokens","total_tokens")):
            value = getattr(usage, attr, None)
            fields[field] = value if type(value) is int else None
        payload = json.loads(response.choices[0].message.content)
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
        yield payload, fields
        status = "success"
    except Exception as exc:
        code = getattr(exc, "status_code", None)
        reasons = {400:"request_rejected", 401:"authentication_failed", 403:"permission_denied",
                   404:"resource_unavailable", 429:"rate_limited"}
        fields["detail"] = reasons.get(code, status)
        fields.update(error_type=type(exc).__name__, status_code=code if isinstance(code,int) else None)
        state().update(failure=status, fallback=True)
        raise
    finally:
        fields["latency_ms"] = round((time.monotonic()-start)*1000)
        event("groq", status=status, **fields)
