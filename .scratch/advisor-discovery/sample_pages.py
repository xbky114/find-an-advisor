"""Collect one shared set of public samples. Keep raw pages outside the repository."""
import hashlib
import json
import sys
import time
from pathlib import Path

from advisor.faculty import Reader

PUBLIC = "https://www.cs.tsinghua.edu.cn"
DIRECTORY = PUBLIC + "/szzk/jzgml.htm"
LIU = PUBLIC + "/info/1121/7037.htm"
TANG = PUBLIC + "/info/1111/3486.htm"
HOME = "https://keg.cs.tsinghua.edu.cn/jietang/"


def collect(directory):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    reader = Reader()
    requests = []
    reader.session.hooks["response"].append(
        lambda response, *a, **kw: requests.append([response.url, response.status_code]))
    pages = {}
    with reader.session:
        for url in (DIRECTORY, LIU, TANG, HOME):
            start = time.perf_counter()
            soup, base, error = reader.read(url, None)
            html = str(soup) if soup else ""
            pages[url] = dict(base=base, html=html, error=error,
                              digest=hashlib.sha256(html.encode()).hexdigest(),
                              elapsed=round(time.perf_counter() - start, 3))
            print(url, base, pages[url]["digest"], error)
    print(requests)
    (path / "samples.json").write_text(json.dumps(dict(pages=pages, requests=requests),
                                                  ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    collect(sys.argv[1])
