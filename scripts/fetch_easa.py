"""Télécharge l'export XML le plus récent d'une page « Easy Access Rules » de l'EASA.

Ordre d'essai (on s'arrête au premier zip valide) :
1. les liens /en/downloads/<n>/en proches du mot « XML » sur la page de la source ;
2. les mêmes liens sur les pages de secours (fallbackPages dans sources.json) ;
3. l'adresse xmlUrl de sources.json, puis les adresses fallbackXmlUrls.
Si rien ne marche : code de sortie 1 et une ALERTE dans report.md (le texte précédent reste dans l'app).
Si une source de secours a servi : note dans report.md, et xmlUrl est mis à jour dans sources.json.
Usage : python fetch_easa.py <id source> <sortie.zip>
"""
import json, re, sys, urllib.request

UA = "Mozilla/5.0 (compatible; quick-ame-content-update)"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()

def xml_links(page_html):
    out = []
    for m in re.finditer(r'href="([^"]*/downloads/\d+/en)"', page_html):
        ctx = page_html[max(0, m.start() - 400): m.end() + 400]
        if re.search(r"\bXML\b", ctx):
            url = m.group(1)
            url = url if url.startswith("http") else "https://www.easa.europa.eu" + url
            if url not in out:
                out.append(url)
    return out

def report(lines):
    with open("report.md", "a", encoding="utf-8") as r:
        r.write("\n".join([""] + lines) + "\n")

def main(source_id, out):
    data = json.load(open("sources.json", encoding="utf-8"))
    src = next(s for s in data["sources"] if s["id"] == source_id)
    errors, candidates = [], []
    for page in [src["url"], *src.get("fallbackPages", [])]:
        try:
            candidates += [u for u in xml_links(get(page).decode("utf-8", "replace")) if u not in candidates]
        except Exception as e:
            errors.append(f"page {page} illisible ({e})")
    for u in [src.get("xmlUrl"), *src.get("fallbackXmlUrls", [])]:
        if u and u not in candidates:
            candidates.append(u)
    for i, url in enumerate(candidates):
        try:
            blob = get(url)
            if not blob.startswith(b"PK"):
                raise ValueError("pas un zip (page anti-robot ou page d'erreur ?)")
        except Exception as e:
            errors.append(f"{url} : {e}")
            continue
        open(out, "wb").write(blob)
        print(f"{source_id} : {url} ({len(blob)} octets)")
        if errors:
            report([f"## {src['title']} : source principale indisponible, secours utilisé",
                    *[f"- {e}" for e in errors], f"- Source utilisée : {url}"])
        if url != src.get("xmlUrl"):
            src["xmlUrl"] = url
            json.dump(data, open("sources.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return 0
    report([f"## ⚠️ ALERTE : {src['title']} introuvable",
            "Aucune adresse n'a donné le fichier XML. Le texte officiel précédent reste dans l'app.",
            *[f"- {e}" for e in errors],
            f"À faire : télécharger le XML sur {src['url']} et le donner à Claude."])
    print("\n".join(errors), file=sys.stderr)
    return 1

if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
