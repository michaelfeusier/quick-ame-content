"""Index des règles « médicaments » : passages EASA extraits mot à mot du texte officiel
(officialTexts de content.json), tableau FAA et notes AMS (data/medication_classes.json).
Sans IA. Usage : python scripts/medication_index.py  (modifie content.json)
"""
import json, re

LABEL = re.compile(r"^\(([a-z]{1,4}|\d{1,2}|[A-Z])\)\s*")

def main():
    content = json.load(open("content.json", encoding="utf-8"))
    spec = json.load(open("data/medication_classes.json", encoding="utf-8"))
    official = content.get("officialTexts", {})
    classes = []
    for c in spec["classes"]:
        kws = [k.lower() for k in c["keywords"]]
        passages, seen = [], set()
        for key in ("aircrew", "atco"):
            for p in official.get(key, {}).get("paragraphs", []):
                for line in p["text"].split("\n"):
                    low = line.lower()
                    if any(k in low for k in kws) and (p["code"], line) not in seen:
                        seen.add((p["code"], line))
                        m = LABEL.match(line)
                        passages.append({"source": key, "code": p["code"], "kind": p["kind"],
                                         "title": p["title"], "label": m.group(0).strip() if m else None,
                                         "text": line[m.end():] if m else line})
        notes = [n for n in spec.get("amsNotes", []) if n.get("classId") == c["id"]]
        classes.append({"id": c["id"], "label": c["label"], "keywords": c["keywords"],
                        "easa": passages, "faa": c.get("faa"), "ams": notes})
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
