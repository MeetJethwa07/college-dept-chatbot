"""Read-only targeted college data access and routing."""
import re
import sqlite3
from difflib import SequenceMatcher
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()

def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

def has(text, value):
    return bool(re.search(r"(?<!\w)" + re.escape(norm(value)) + r"(?!\w)", norm(text)))

def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params)]

def route(query, previous=""):
    q = norm(query)
    if q in {"hi", "hello", "hey", "hey buddy", "thanks", "thank you", "bye", "ok", "okay"}:
        return "social", query
    # Resolve short follow-up questions against the most recent user topic.
    if previous and re.match(r"^(and |what about |how about |what is (his|her|their)|where is (his|her|their)|his |her |their |on )", q):
        query = query + " ; " + previous
    return "lookup", query

def lookup(query, db_path=ROOT / "college.db"):
    q = norm(query)
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        faculty = rows(conn, "SELECT faculty_code,name,email,cabin FROM faculty_new")
        subjects = rows(conn, "SELECT subject_code,subject_name FROM subjects")
        people = [f for f in faculty if has(q, f["faculty_code"]) or has(q, f["name"])
                  or any(len(part) >= 4 and has(q, part) for part in f["name"].split())]
        courses = [s for s in subjects if has(q, s["subject_code"]) or has(q, s["subject_name"])]
        # Only fuzzy-match names in explicit faculty queries; never fuzzy-match short codes.
        if not people and any(has(q, x) for x in ("faculty", "professor", "teacher", "cabin", "email", "sir", "maam", "who is")):
            words = [word for word in q.split() if len(word) >= 5]
            matches = []
            for f in faculty:
                score = max((SequenceMatcher(None, word, part.lower()).ratio()
                             for word in words for part in f["name"].split() if len(part) >= 5), default=0)
                if score >= .85:
                    matches.append((score, f))
            matches.sort(key=lambda item: item[0], reverse=True)
            if matches and (len(matches) == 1 or matches[0][0] > matches[1][0] + .05):
                people = [matches[0][1]]
        day = next((day for day in DAYS if has(query.split(" ; ")[0], day) or has(query.split(" ; ")[0], day[:3])), None) or next((day for day in DAYS if has(q, day) or has(q, day[:3])), None)
        current = query.split(" ; ")[0]
        if has(current, "tomorrow") or has(current, "today"):
            now = datetime.now(ZoneInfo("Asia/Kolkata"))
            day = (now + timedelta(days=has(current, "tomorrow"))).strftime("%A").lower()
        notice = any(has(q, x) for x in ("notice", "notices", "announcement", "announcements"))
        timetable = any(has(q, x) for x in ("timetable", "time table", "schedule", "lecture", "lectures", "class", "classes", "practical", "practicals", "period", "periods"))
        if (day and (timetable or people or courses or re.search(r"\b(?:fy|sy|ty|ly)\s*-?\s*[a-z]", query.lower())) or timetable) and not (courses and any(has(q,x) for x in ("who","teach","teaches","teacher","faculty")) or any(has(q,x) for x in ("admission","admissions","first year","attendance","policy","exam","exam timetable"))):
            data = rows(conn, """SELECT t.day,t.time_from,t.time_to,t.subject,
                coalesce(s.subject_name,t.subject) AS subject_name,t.room,
                t.faculty,coalesce(f.name,t.faculty) AS faculty_name,t.class_group
                FROM timetable t LEFT JOIN subjects s ON t.subject=s.subject_code
                LEFT JOIN faculty_new f ON t.faculty=f.faculty_code
                ORDER BY CASE lower(trim(t.day)) WHEN 'monday' THEN 1 WHEN 'tuesday' THEN 2
                WHEN 'wednesday' THEN 3 WHEN 'thursday' THEN 4 WHEN 'friday' THEN 5 ELSE 6 END,t.time_from""")
            groups = re.findall(r"\b(?:fy|sy|ty|ly)\s*-?\s*[a-z]\s*\d?\b", query.lower())
            group = re.sub(r"[^a-z0-9]", "", groups[0]) if groups else ""
            def group_match(r):
                actual = re.sub(r"[^a-z0-9]", "", r["class_group"].lower())
                return not group or actual == group or (group.endswith(("1","2","3")) and actual == group[:-1]) or (not group[-1:].isdigit() and actual.startswith(group))
            data = [r for r in data if (not day or norm(r["day"]) == day) and group_match(r)
                    and (not courses or r["subject"] in {s["subject_code"] for s in courses})
                    and (not people or r["faculty"] in {f["faculty_code"] for f in people})]
            return "timetable", data[:60]
        if notice:
            return "notices", rows(conn, "SELECT title,description,category,posted_on FROM notices ORDER BY posted_on DESC,id DESC LIMIT 5")
        if courses and not any(has(q, x) for x in ("syllabus", "curriculum", "semester", "admission", "admissions")):
            result = []
            for s in courses:
                mapping = rows(conn, """SELECT f.name,f.faculty_code,f.email,f.cabin,fs.role FROM faculty_subjects fs
                    JOIN faculty_new f ON f.faculty_code=fs.faculty_code WHERE fs.subject_code=?""", (s["subject_code"],))
                result.append({**s,"faculty":mapping})
            return "subjects", result
        if people and not any(has(q, x) for x in ("principal", "hod", "head of department")):
            return "faculty", people
        if any(has(q,x) for x in ("faculty list","all faculty","list of faculty","list of teachers")):
            return "faculty", faculty
    return "knowledge", []

def render_structured(kind, data):
    if not data:
        return "I couldn't find matching records in the college database. Please check the day, class group or name and try again."
    if kind == "faculty":
        return "\n\n".join(f"**{r['name']} ({r['faculty_code']})**\nEmail: {r['email']}\nCabin: {r['cabin']}" for r in data)
    if kind == "subjects":
        return "\n\n".join(f"**{r['subject_name']} ({r['subject_code']})**\n" +
            ("\n".join(f"- {f['name']} ({f['role']}) — Cabin {f['cabin']}, {f['email']}" for f in r['faculty']) or "No faculty mapping available.") for r in data)
    if kind == "timetable":
        return "\n".join(f"- {r['day']} {r['time_from']}–{r['time_to']}: {r['subject_name']} | {r['class_group']} | {r['room']} | {r['faculty_name']}" for r in data)
    return "\n\n".join(f"**{r['title']}** ({r['posted_on']})\n{r['description']}" for r in data)
