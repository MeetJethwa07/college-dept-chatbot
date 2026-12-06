"""File-based corpus with atomic writes and a cross-process writer lock."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from filelock import FileLock

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "pages.json"
NOTICES = ROOT / "notices.json"

def read(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

def update(path, default, change):
    with FileLock(str(path) + ".lock", timeout=10):
        value = read(path, default)
        if not change(value):
            return False
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            try:
                json.dump(value,tmp,ensure_ascii=False,indent=2)
                tmp.flush()
                os.fsync(tmp.fileno())
            except BaseException:
                tmp.close()
                Path(tmp.name).unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp.name,path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return True

def save_page(url, sections, path=PAGES):
    sections = list(dict.fromkeys(item.strip() for item in sections if item.strip()))
    def replace(pages):
        if not sections or pages.get(url) == sections:
            return False
        pages[url] = sections
        return True
    return update(path, {}, replace)

def documents(path=PAGES):
    return [(body, {"source":url,"managed":True}) for url,sections in read(path,{}).items()
            for body in sections]

def notices():
    return sorted(read(NOTICES,[]),key=lambda n:(n["posted_on"],n["id"]),reverse=True)

def add_notice(title,description,category,date):
    def append(items):
        items.append(dict(id=max((r["id"] for r in items),default=0)+1,title=title,
                          description=description,category=category,posted_on=date))
        return True
    update(NOTICES,[],append)

def delete_notice(notice_id):
    def remove(items):
        items[:] = [r for r in items if r["id"] != notice_id]
        return True
    update(NOTICES,[],remove)


def replace_pages(pages, path=PAGES):
    """Publish one complete crawl under the same writer lock as incremental updates."""
    seen = set()
    unique = {}
    for url, sections in pages.items():
        fresh = []
        for section in sections:
            if section.strip() and section not in seen:
                fresh.append(section)
                seen.add(section)
        if fresh:
            unique[url] = fresh
    if not unique:
        raise ValueError("Cannot publish an empty crawl")
    def replace(current):
        current.clear()
        current.update(unique)
        return True
    return update(path, {}, replace)
