"""Refresh official English HTML pages. Run python -m scraper.ingest --max-pages 80."""
from collections import deque
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import requests

from rag.web_store import replace_pages

BASE_URL = "https://kjsit.somaiya.edu.in/en/"
ADMISSIONS = [urljoin(BASE_URL, "admission/" + track + "-year-bachelor-of-engineering")
              for track in ("first", "second")]

def canonical(base, href):
    parts = urlsplit(urljoin(base, href))
    if parts.scheme != "https" or parts.netloc != "kjsit.somaiya.edu.in":
        return None
    path = parts.path.rstrip("/")
    if not (path == "/en" or path.startswith("/en/")) or "." in path.split("/")[-1]:
        return None
    tab = re.fullmatch(r"vthmstablink=vtmhs[0-9]+", parts.query)
    return "https://" + parts.netloc + path + ("/" if path == "/en" else "") + ("?" + parts.query if tab else "")

def extract(html, url):
    soup = BeautifulSoup(html, "html.parser")
    links = list(dict.fromkeys(u for a in soup.select("a[href]") if (u := canonical(url, a["href"]))))
    title = soup.title.get_text(" ",strip=True) if soup.title else url.split("/")[-1]
    for el in soup.select("header,footer,nav,script,style,form,noscript,.navbar,.breadcrumb,[role=navigation]"):
        el.decompose()
    main = soup.select_one("main,article,[role=main]") or soup.body
    if not main:
        return [],links
    heading, blocks, chunk = title, [], []
    def flush():
        if chunk:
            blocks.append(heading + "\n" + "\n".join(chunk))
            chunk.clear()
    for el in main.select("h1,h2,h3,h4,h5,h6,p,li,tr,dt,dd"):
        if el.find_parent(["li","tr","p"]):
            continue
        value = " ".join(el.stripped_strings)
        if not value:
            continue
        if re.fullmatch("h[1-6]",el.name):
            flush()
            heading = title + " | " + value
        else:
            words = value.split()
            for start in range(0,len(words),160):
                chunk.append(" ".join(words[start:start+160]))
                if sum(len(line.split()) for line in chunk) >= 120:
                    flush()
    flush()
    return blocks, links

def crawl(max_pages=80):
    topics = ["introduction","programme/electronics-and-telecommunication-engineering","programme/computer-engineering","placement","about-library","academic-calendar","contact-us","notices","principal-words","examination-overview","student-committees","infrastructure"]
    queue = deque([BASE_URL,*ADMISSIONS,*(urljoin(BASE_URL,topic) for topic in topics)])
    visited = set()
    pages = {}
    failed = set()
    with requests.Session() as session:
        session.headers["User-Agent"] = "KJSIT-Department-Chatbot/1.0"
        while queue and len(visited) < max_pages:
            url = queue.popleft()
            if url in visited:
                continue
            visited.add(url)
            try:
                response = session.get(url,timeout=12,allow_redirects=False)
                if response.is_redirect:
                    target = canonical(url,response.headers.get("Location",""))
                    if target and target not in visited:
                        queue.appendleft(target)
                    continue
                response.raise_for_status()
                if "html" not in response.headers.get("Content-Type",""):
                    continue
                blocks,links = extract(response.content,url)
                if blocks:
                    pages[url] = list(dict.fromkeys(blocks))
                queue.extend(link for link in links if link not in visited)
            except requests.RequestException as exc:
                failed.add(url)
                print(f"{url}: {type(exc).__name__}")
            time.sleep(.25)
    if BASE_URL not in pages or any(url not in pages for url in ADMISSIONS) or len(failed) > len(pages):
        print("Crawl incomplete; previous corpus retained.")
        return 0
    replace_pages(pages)
    print(f"Processed {len(pages)} pages with content and published deduplicated sections. Failed URLs: {len(failed)}.")
    return len(pages)
