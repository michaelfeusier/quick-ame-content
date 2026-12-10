"""Reporte les parties générées automatiquement sur la dernière version de main.

La mise à jour hebdomadaire dure jusqu'à 30 minutes (index AIPS). Si quelqu'un pousse sur main pendant
ce temps, le push du robot est refusé. Ce script, lancé après `git reset --hard origin/main`, reprend
les parties produites par les scripts (jamais les fiches écrites à la main) :

- content.json : officialTexts, medicationIndex, drivingIndex, experts, marques « review » des fiches,
  entrées de changelog ajoutées par le robot ; la version est réincrémentée depuis celle de main ;
- sources.json : lastSeen et xmlUrl de chaque source.

Usage : python rebase_generated.py <content base> <content généré> <sources généré>
  (<content base> = content.json au début de la mise à jour ; les fichiers de main sont dans le dossier courant)
"""
import datetime, json, sys

GENERATED = ("officialTexts", "medicationIndex", "drivingIndex", "experts")

def load(p):
    return json.load(open(p, encoding="utf-8"))

def main(base_path, gen_path, gen_sources_path):
    base, gen, main_c = load(base_path), load(gen_path), load("content.json")
    changed = False
    for key in GENERATED:
        if key in gen and gen.get(key) != base.get(key):
            main_c[key] = gen[key]
            changed = True
    reviews = {d["id"]: d.get("review") for d in gen.get("diagnoses", []) if d.get("review")}
    base_reviews = {d["id"]: d.get("review") for d in base.get("diagnoses", []) if d.get("review")}
    for d in main_c.get("diagnoses", []):
        r = reviews.get(d["id"])
        if r and r != base_reviews.get(d["id"]):
            d["review"] = r
            changed = True
    new_notes = [c for c in gen.get("changelog", []) if c not in base.get("changelog", [])]
    if changed:
        today = datetime.date.today().isoformat()
        y, m = today[:4], today[5:7]
        v = main_c["version"].split(".")
        n = int(v[2]) + 1 if v[:2] == [y, m] else 1
        main_c["version"] = f"{y}.{m}.{n}"
        main_c["publishedAt"] = today
        for note in reversed(new_notes):
            # « 2026.12.21 : … » → numéro de la nouvelle version.
            head, sep, rest = note.partition(" : ")
            note = f"{main_c['version']} : {rest}" if sep and head.count(".") == 2 and head[:4].isdigit() else note
            main_c["changelog"].insert(0, note)
        json.dump(main_c, open("content.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    gs = {s["id"]: s for s in load(gen_sources_path)["sources"]}
    src = load("sources.json")
    for s in src["sources"]:
        g = gs.get(s["id"])
        if g:
            for k in ("lastSeen", "xmlUrl"):
                if k in g:
                    s[k] = g[k]
    json.dump(src, open("sources.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("Parties générées reportées sur main." if changed else "Rien de généré à reporter.")

if __name__ == "__main__":
    main(*sys.argv[1:])
