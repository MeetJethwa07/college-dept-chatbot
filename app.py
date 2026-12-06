import os
import re
from datetime import date
from rag import web_store
from html import escape
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from dotenv import load_dotenv
from groq import Groq
from backend.chat import answer
from backend.interpret import interpret

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY')
if not app.secret_key:
    raise RuntimeError('FLASK_SECRET_KEY is not set')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD')
GROQ_API_KEY = os.getenv('GROQ_API_KEY')
groq_client = Groq(api_key=GROQ_API_KEY, timeout=15, max_retries=1) if GROQ_API_KEY else None
app.config.update(MAX_CONTENT_LENGTH=16384, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

@app.get('/health')
def health():
    return jsonify(status='ok'), 200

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
        source_request = re.fullmatch(
            r"(?:(?:please )?(?:show|give|send|share)(?: me)? (?:the |your )?)?(?:sources?|links?|references?|citations?)(?: please)?"
            r"|(?:from )?where (?:did you (?:get|find)|you (?:got|found)|is) (?:this|that|it|the)(?: information| info| answer)?(?: from)?"
            r"|what(?:'s| is) (?:the |your )?source(?: for (?:this|that))?",
            message.lower().strip(" .!?"))
        if plan[0] == "sources" or source_request:
            links = session.get("answer_sources", [])
            if links:
                return jsonify(reply="Here are the college pages used for my previous answer.", sources=links)
            return jsonify(reply="I have no recorded web link for the previous answer.", sources=[])
        reply, sources = answer(message, previous, groq_client, history, plan=plan)
        if plan[0] != 'social' and message.lower() not in {'hi','hello','hey','thanks','thank you','bye','ok','okay'}:
            session['answer_sources'] = sources
            session['last_question'] = message[:500]
            session['recent_turns'] = (history + [{'question': message[:150], 'answer': reply[:250]}])[-3:]
        session.pop('chat_history', None)
        return jsonify(reply=escape(reply, quote=False), sources=sources)
    except Exception:
        app.logger.exception('Chat request failed')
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
