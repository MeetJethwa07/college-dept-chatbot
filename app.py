import os
from datetime import date
from rag import web_store
from html import escape
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from dotenv import load_dotenv
import hmac
import time
from threading import Lock
from backend.provider import completion, event, make_client, model, state
from backend.chat import answer
from backend.interpret import interpret

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY')
if not app.secret_key:
    raise RuntimeError('FLASK_SECRET_KEY is not set')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD')
GROQ_API_KEY = os.getenv('GROQ_API_KEY')
groq_client = make_client(GROQ_API_KEY)
app.config.update(MAX_CONTENT_LENGTH=16384, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

@app.get('/health')
def health():
    return jsonify(status='ok'), 200

probe_lock = Lock()
next_probe = 0.0


@app.post("/health/groq")
def groq_health():
    global next_probe
    token = os.getenv("GROQ_DIAGNOSTIC_TOKEN", "")
    supplied = request.headers.get("Authorization", "")
    if not token or not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
        return jsonify(status="unauthorized"), 403
    with probe_lock:
        now = time.monotonic()
        if now < next_probe:
            return jsonify(status="cooldown"), 429
        next_probe = now + 60
    try:
        messages = [{"role":"user","content":'Return JSON {"ok":true}.'}]
        with completion(groq_client, "diagnostic", messages, 32) as (payload, fields):
            if payload.get("ok") is not True:
                raise ValueError("Unexpected probe response")
        return jsonify(status="success", key_configured=bool(GROQ_API_KEY), request_id=state()["request_id"],
                       usage_verified=bool(fields["total_tokens"]), **fields)
    except Exception:
        return jsonify(status=state().get("failure"), model=model(), key_configured=bool(GROQ_API_KEY),
                       request_id=state()["request_id"]), 503


def chat_reply(reply, sources, method):
    trace = state()
    trace["method"] = method
    event("chat")
    if trace.get("failure"):
        reply = "AI processing was unavailable for this turn.\n\n" + reply
    response = jsonify(reply=escape(reply, quote=False), sources=sources)
    response.headers["X-Request-ID"] = trace["request_id"]
    response.headers["X-Response-Method"] = method
    return response


@app.route('/chat', methods=['POST'])
def chat():
    data = request.get_json(silent=True)
    message = data.get('message') if isinstance(data, dict) else None
    if not isinstance(message, str) or not message.strip():
        return jsonify(reply='Please type something.', sources=[])
    message = message.strip()
    if len(message) > 1000:
        return jsonify(reply='Please keep your question under 1000 characters.', sources=[]), 400
    try:
        history = session.get('recent_turns', [])
        previous = session.get("last_question", "")
        plan = interpret(message, previous, history, groq_client)
        state()["intent"] = plan[0]
        if plan[0] == "sources":
            links = session.get("answer_sources", [])
            if links:
                return chat_reply("Here are the links used for my previous answer.", links, "SOURCE_HISTORY")
            return chat_reply("I have no recorded web link for the previous answer.", [], "SOURCE_HISTORY")
        reply, sources = answer(message, previous, groq_client, history, plan=plan)
        if plan[0] != "social" and not state().get("failure"):
            session['answer_sources'] = sources
            session['last_question'] = message[:500]
            session['recent_turns'] = (history + [{'question': message[:150], 'answer': reply[:250]}])[-3:]
        session.pop('chat_history', None)
        method = {"creator":"CREATOR_PROFILE","general":"GENERAL_LLM"}.get(plan[0], "LOCAL_FALLBACK" if state()["fallback"] else "LLM")
        return chat_reply(reply, sources, state().get("method", method))
    except Exception:
        event('chat', method='internal_error')
        return jsonify(reply='Something went wrong. Please try again later.', sources=[]), 500

# ================= ADMIN ROUTES =================

@app.route("/chat-widget")
def index():
    return render_template("index.html")

@app.route("/")
@app.route("/home")
def home():
    return render_template("home.html")

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if ADMIN_PASSWORD and request.form.get("password") == ADMIN_PASSWORD:
            session["admin_logged_in"] = True
            return redirect(url_for("admin"))
        return "❌ Wrong password", 401
    return render_template("admin_login.html")

@app.route("/admin")
def admin():
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login"))

    records = web_store.notices()
    notices = [tuple(r[k] for k in ("id","title","description","category","posted_on")) for r in records]
    return render_template("admin.html", notices=notices, notice_count=len(records),
                           faculty_count="—", timetable_count="—", chat_count="—")

@app.route("/admin/add-notice", methods=["POST"])
def add_notice():
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login"))

    web_store.add_notice(request.form.get("title",""),request.form.get("description",""),
                         request.form.get("category",""),date.today().isoformat())
    return redirect(url_for("admin"))

@app.route("/admin/delete-notice/<int:notice_id>", methods=["POST"])
def delete_notice(notice_id):
    if not session.get("admin_logged_in"):
        return redirect(url_for("admin_login"))

    web_store.delete_notice(notice_id)
    return redirect(url_for("admin"))

@app.route("/admin-logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


# ================= RUN =================

if __name__ == "__main__":
    app.run(debug=False)
