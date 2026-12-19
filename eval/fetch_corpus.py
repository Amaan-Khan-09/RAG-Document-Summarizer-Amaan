"""Download the evaluation corpus: 24 Python Enhancement Proposals (PEPs).

Why PEPs: they are public domain, plain text, technical, and the Python 3.0-era
ones are deliberately *similar to each other* (three are about exceptions, three
about renamed built-ins, and so on), so retrieval has to tell near-neighbours
apart instead of matching one obviously unique document.

Run:  python eval/fetch_corpus.py        (skips files already downloaded)
"""
import os, sys, time, urllib.request

PEPS = [3102, 3104, 3105, 3106, 3107, 3109, 3110, 3111, 3114, 3115, 3120, 3123,
        3129, 3132, 3134, 3135, 3137, 3141, 3147, 3148, 3149, 3151, 3155, 3138]
URL = "https://raw.githubusercontent.com/python/peps/main/peps/pep-{n:04d}.rst"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "corpus")


def fetch(n):
    path = os.path.join(OUT, f"pep-{n:04d}.txt")
    if os.path.exists(path) and os.path.getsize(path) > 500:
        return path, "cached"
    req = urllib.request.Request(URL.format(n=n), headers={"User-Agent": "rag-eval-lab"})
    for attempt in range(5):
        try:
            data = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(data)
            return path, f"{len(data):,} chars"
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 * (attempt + 1))
    return path, f"FAILED: {err}"


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for n in PEPS:
        print(f"PEP {n}:", fetch(n)[1])
