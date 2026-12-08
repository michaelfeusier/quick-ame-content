"""Télécharge l'export XML le plus récent d'une page « Easy Access Rules » de l'EASA.

Cherche sur la page les liens /en/downloads/<n>/en proches du mot « XML » ;
à défaut, utilise l'URL xmlUrl de sources.json.
Usage : python fetch_easa.py <id source> <sortie.zip>
"""
import json, re, sys, urllib.request

UA = "Mozilla/5.0 (compatible; quick-ame-content-update)"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()

def find_xml_link(page_html):
    for m in re.finditer(r'href="([^"]*/downloads/\d+/en)"', page_html):
        ctx = page_html[max(0, m.start() - 400): m.end() + 400]
        if re.search(r"\bXML\b", ctx):
            url = m.group(1)
            return url if url.startswith("http") else "https://www.easa.europa.eu" + url
    return None

def main(source_id, out):
    src = next(s for s in json.load(open("sources.json", encoding="utf-8"))["sources"] if s["id"] == source_id)
    url = None
    try:
        url = find_xml_link(get(src["url"]).decode("utf-8", "replace"))
    except Exception as e:
        print(f"Page {src['url']} illisible ({e}) : URL de secours.")
    url = url or src["xmlUrl"]
    data = get(url)
    if not data.startswith(b"PK"):
        raise SystemExit(f"{url} n'est pas un zip.")
    open(out, "wb").write(data)
    print(f"{source_id} : {url} ({len(data)} octets)")

if __name__ == "__main__":
    main(*sys.argv[1:])
