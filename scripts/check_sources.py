"""Contrôle hebdomadaire : détecte une nouvelle révision des sources officielles.

Ne modifie jamais content.json : il signale seulement (fichier report.md)
les sources qui ont changé, pour relecture par un AME avant publication.
"""
import json, re, sys, urllib.parse, urllib.request

UA = "Mozilla/5.0 (compatible; quick-ame-content-check)"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")

FEDLEX_SPARQL = "https://fedlex.data.admin.ch/sparqlendpoint"

def fedlex_marker(eli):
    """Dernière version consolidée d'un texte du recueil systématique (RS), via le SPARQL public de Fedlex.
    Renvoie « AAAA-MM-JJ » (date d'application de la dernière version), suivi de « abrogé le … » si le texte n'est plus en vigueur."""
    uri = "https://fedlex.data.admin.ch/eli/cc/" + eli
    q = ("PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#>\n"
         "SELECT (MAX(?d) AS ?last) (MAX(?e) AS ?end) WHERE {"
         f" OPTIONAL {{ ?c jolux:isMemberOf <{uri}> ; jolux:dateApplicability ?d . }}"
         f" OPTIONAL {{ <{uri}> jolux:dateNoLongerInForce ?e . }} }}")
    body = urllib.parse.urlencode({"query": q}).encode()
    req = urllib.request.Request(FEDLEX_SPARQL, data=body, headers={
        "User-Agent": UA, "Accept": "application/sparql-results+json",
        "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rows = json.load(r)["results"]["bindings"]
    if not rows or "last" not in rows[0]:
        return None
    m = rows[0]["last"]["value"][:10]
    if "end" in rows[0]:
        m += " (abrogé le " + rows[0]["end"]["value"][:10] + ")"
    return m

def bazl_marker(html):
    """Page OFAC : la liste des PDF publiés (noms de fichiers, qui portent la date ou la révision)."""
    names = sorted({urllib.parse.unquote(h.rsplit("/", 1)[-1])
                    for h in re.findall(r'href="([^"]+\.pdf)[^"]*"', html)})
    return " | ".join(names) if names else "(aucun PDF)"

def marker(src, html):
    if src["kind"] == "bazl-page":
        return bazl_marker(html)
    if src["kind"] == "easa-ear":
        m = re.search(r"Revision from\s+((?:%s)\s+\d{4})" % MONTHS, html)
        return m.group(1) if m else None
    if src["kind"] == "eurlex-consolidated":
        dates = re.findall(re.escape(src["celex"]) + r"-(\d{8})", html)
        return max(dates) if dates else None
    return None

def main(path="sources.json", report="report.md"):
    data = json.load(open(path, encoding="utf-8"))
    changed, errors = [], []
    for src in data["sources"]:
        if src.get("manual"):
            continue
        m, tried = None, []
        for url in [src["url"], *src.get("fallbackPages", [])]:
            try:
                m = fedlex_marker(src["eli"]) if src["kind"] == "fedlex" else marker(src, fetch(url))
            except Exception as e:  # réseau, blocage, page déplacée…
                tried.append(f"{url} ({e})")
                continue
            if m is not None:
                break
            tried.append(f"{url} (repère introuvable)")
        if m is not None and tried:
            errors.append(f"- {src['title']} : page principale indisponible, page de secours utilisée. Essais : "
                          + " ; ".join(tried))
        if m is None and tried and len(tried) == 1 + len(src.get("fallbackPages", [])) and "repère" not in tried[-1]:
            errors.append(f"- {src['title']} : erreur de lecture (" + " ; ".join(tried) + ")")
            continue
        if m is None:
            errors.append(f"- {src['title']} : repère de révision introuvable, vérifier à la main : {src['url']}")
        elif m != src.get("lastSeen"):
            changed.append(f"- **{src['title']}** : {src.get('lastSeen') or 'inconnu'} → **{m}**\n"
                           f"  Concerne : {', '.join(src['affects'])}. Lien : {src['url']}")
            src["lastSeen"] = m
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    lines = []
    if changed:
        lines += ["## Nouvelles révisions détectées", *changed, "",
                  "À faire : relire les fiches concernées, mettre à jour content.json "
                  "(version, dates de source) puis pousser : la publication signée est automatique. "
                  "Pour une base légale suisse (Fedlex) : télécharger la nouvelle version PDF FR et DE "
                  "et l'importer dans la Bibliothèque de l'app (AppMedCab, Content/Library)."]
    if errors:
        lines += ["", "## ⚠️ ALERTE : contrôles impossibles ou sources déplacées", *errors,
                  "", "Rien n'est perdu : l'app garde le contenu précédent. Demande à Claude de retrouver la source."]
    open(report, "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines) or "Aucun changement.")

if __name__ == "__main__":
    main(*sys.argv[1:])
