"""Index des règles « médicaments » : passages EASA extraits mot à mot du texte officiel
(officialTexts de content.json), tableau FAA et notes AMS (data/medication_classes.json).
Sans IA. Usage : python scripts/medication_index.py  (modifie content.json)
"""
import json, re

LABEL = re.compile(r"^\(([a-z]{1,4}|\d{1,2}|[A-Z])\)\s*")
ROMANS = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv"}

def with_paths(text):
    """Lignes avec leur chemin complet de numérotation, ex. « (b)(1) » (même logique que l'app)."""
    stack, last_letter, out = [None] * 4, None, []
    for line in text.split("\n"):
        m = LABEL.match(line)
        if not m:
            out.append((None, line)); continue
        inner = m.group(1)
        if inner.isdigit(): level = 2
        elif len(inner) == 1 and inner.isupper(): level = 4
        elif inner in ROMANS and not (len(inner) == 1 and last_letter and ord(inner) == ord(last_letter) + 1): level = 3
        else: level, last_letter = 1, inner[0]
        stack[level - 1] = f"({inner})"
        for l in range(level, 4): stack[l] = None
        out.append(("".join(x for x in stack[:level] if x), line[m.end():]))
    return out

def main():
    content = json.load(open("content.json", encoding="utf-8"))
    spec = json.load(open("data/medication_classes.json", encoding="utf-8"))
    official = content.get("officialTexts", {})
    classes = []
    for c in spec["classes"]:
        kws = [k.lower() for k in c["keywords"]]
        excl = [k.lower() for k in c.get("exclude", [])]
        passages, seen = [], set()
        for key in ("aircrew", "atco"):
            for p in official.get(key, {}).get("paragraphs", []):
                for path, line in with_paths(p["text"]):
                    low = line.lower()
                    if len(line) < 30 or not any(k in low for k in kws) or any(k in low for k in excl):
                        continue
                    if (p["code"], line) in seen:
                        continue
                    seen.add((p["code"], line))
                    passages.append({"source": key, "code": p["code"], "kind": p["kind"],
                                     "title": p["title"], "label": path, "text": line})
        notes = [n for n in spec.get("amsNotes", []) if n.get("classId") == c["id"]]
        national = [{k: v for k, v in n.items() if k != "classId"}
                    for n in spec.get("nationalNotes", []) if n.get("classId") == c["id"]]
        classes.append({"id": c["id"], "label": c["label"], "keywords": c["keywords"],
                        "easa": passages, "faa": c.get("faa"), "ams": notes, "national": national})
    content["medicationIndex"] = {
        "principles": spec.get("principles", []), "faaSource": spec["faaSource"], "faaGeneralRule": spec["faaGeneralRule"],
        "easaPubTimes": {k: v.get("pubTime") for k, v in official.items()},
        "classes": classes,
    }
    json.dump(content, open("content.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    for c in classes:
        print(f"{c['id']}: {len(c['easa'])} passage(s) EASA, FAA {(c['faa'] or {}).get('status', '—')}, {len(c['ams'])} note(s) AMS")

if __name__ == "__main__":
    main()
