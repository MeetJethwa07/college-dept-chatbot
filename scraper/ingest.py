"""Refresh the file-based KJSIT retrieval corpus."""
import argparse
from scraper.scraper import crawl, extract

ingest_website = crawl

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-pages",type=int,default=80)
    if not ingest_website(parser.parse_args().max_pages):
        raise SystemExit(1)
