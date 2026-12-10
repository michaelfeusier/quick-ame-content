"""Intègre le texte officiel extrait (easa_xml.py) dans content.json, sans IA.

- remplace officialTexts[<clé>] par le nouveau texte ;
- compare chaque paragraphe à la version précédente (empreinte du texte) ;
- signale « à revoir » les fiches dont un paragraphe source a changé ;
- incrémente la version si quelque chose a changé et écrit report.md.
Usage : python update_content.py aircrew=/tmp/med.json ara=/tmp/ara.json atco=/tmp/atco.json
"""
import datetime, hashlib, json, re, sys

TITLES = {
    "aircrew": ("EASA Easy Access Rules for Aircrew — Part-MED",
                "https://www.easa.europa.eu/en/document-library/easy-access-rules/easy-access-rules-aircrew"),
    "ara": ("EASA Easy Access Rules for Aircrew — Part-ARA, sous-partie MED (autorité)",
            "https://www.easa.europa.eu/en/document-library/easy-access-rules/easy-access-rules-aircrew"),
    "atco": ("EASA Easy Access Rules for ATCOs — ATCO.MED",
             "https://www.easa.europa.eu/en/document-library/easy-access-rules/easy-access-rules-air-traffic-controllers-licensing-and-certification"),
}
# Page « Easy Access Rules » en ligne (bouton « Voir sur EASA » ; lien direct = page + « ?erules-id=<id>#<id> »).
# L'adresse ATCO porte le mois de la révision : à contrôler à chaque nouvelle publication.
ONLINE = "https://www.easa.europa.eu/en/document-library/easy-access-rules/online-publications/"
ONLINE_URLS = {
    "aircrew": ONLINE + "easy-access-rules-aircrew-regulation-eu-no-11782011",
    "ara": ONLINE + "easy-access-rules-aircrew-regulation-eu-no-11782011",
    "atco": ONLINE + "easy-access-rules-atco-revision-november-2026",
}
KEEP = ("code", "title", "kind", "parent", "regulatorySource", "applicabilityDate", "erulesId", "text")

def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

def base(code):
    return re.sub(r"^(AMC|GM)\d*\s+", "", code)

def belongs(code, section):
    b = base(code)
    return b == section or b.startswith(section + "(") or b.startswith(section + " ")

def main(args):
    content = json.load(open("content.json", encoding="utf-8"))
    official = content.setdefault("officialTexts", {})
    today = datetime.date.today().isoformat()
    report, changed_codes = [], {}
    for arg in args:
        key, path = arg.split("=", 1)
        new = json.load(open(path, encoding="utf-8"))
        old = official.get(key)
        if old and old.get("pubTime") == new["pubTime"]:
            continue
        old_map = {p["code"]: sha(p["text"]) for p in (old or {}).get("paragraphs", [])}
        new_map = {p["code"]: sha(p["text"]) for p in new["paragraphs"]}
        if old:
            diff = sorted(c for c in set(old_map) | set(new_map) if old_map.get(c) != new_map.get(c))
            changed_codes[key] = diff
            report.append(f"- **{TITLES[key][0]}** : nouvelle publication {new['pubTime'][:10]} "
                          f"(avant {old.get('pubTime', '?')[:10]}), {len(diff)} paragraphe(s) modifié(s) : "
                          + (", ".join(diff) or "aucun"))
        else:
            report.append(f"- **{TITLES[key][0]}** : texte officiel importé ({len(new['paragraphs'])} paragraphes, "
                          f"publication {new['pubTime'][:10]}).")
        official[key] = {
            "title": TITLES[key][0], "url": TITLES[key][1],
            "onlineURL": (old or {}).get("onlineURL") or ONLINE_URLS[key], "pubTime": new["pubTime"],
            "paragraphs": [{k: p.get(k) for k in KEEP} for p in new["paragraphs"]],
        }
    if not report:
        print("Texte officiel inchangé.")
        open("report.md", "w").write("")
        return
    flagged = []
    for dx in content["diagnoses"]:
        sections = {"aircrew": dx["partMedSection"], "atco": "ATCO." + dx["partMedSection"]}
        hits = [c for key, codes in changed_codes.items() if key in sections
                for c in codes if belongs(c, sections[key])]
        if hits:
            prev = dx.get("review") or {"codes": []}
            dx["review"] = {"since": today, "codes": sorted(set(prev["codes"]) | set(hits))}
            flagged.append(f"- {dx['title']} ({dx['partMedSection']}) : {', '.join(hits)}")
    y, m = today[:4], today[5:7]
    v = content["version"].split(".")
    n = int(v[2]) + 1 if v[:2] == [y, m] else 1
    content["version"] = f"{y}.{m}.{n}"
    content["publishedAt"] = today
    content["changelog"].insert(0, f"Texte officiel EASA mis à jour automatiquement le {today}"
                                   + (f" ; {len(flagged)} fiche(s) à revoir." if flagged else "."))
    json.dump(content, open("content.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    lines = ["## Texte officiel EASA mis à jour", *report]
    lines += ["", "Contrôler que les pages « Voir sur EASA » (onlineURL dans content.json) ouvrent la nouvelle édition, surtout ATCO."]
    if flagged:
        lines += ["", "## Fiches signalées « à revoir » dans l'app", *flagged,
                  "", "Demande à Claude de corriger ces résumés à partir du nouveau texte."]
    open("report.md", "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))

if __name__ == "__main__":
    main(sys.argv[1:])
