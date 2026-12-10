"""Liste OFAC des experts médicaux (« Liste Medizinische Fachexperten ») : lien et date seulement.

Le dépôt public ne reproduit PAS la liste (mentions légales d'admin.ch : reproduction soumise à
autorisation écrite ; décision du 10.12.2026, en attendant l'accord de l'AMS). content.json["experts"]
garde seulement le lien vers le PDF de l'OFAC, sa date « Stand », les pages OFAC et le contact de l'AMS,
avec "entries": [] ; l'app publique affiche ce lien.
La liste complète (noms, adresses, téléphones) s'écrit seulement en local avec --out, pour la version
personnelle (fichier privé, jamais publié ici).

- Cherche le PDF le plus récent sur les pages de l'OFAC (plusieurs pages et langues : si l'une
  disparaît, on essaie les autres), puis l'adresse déjà connue en dernier recours.
- Lit le tableau (Ort, Name Vorname, Adresse, Telefon) par la position des mots, sans IA.
- Contrôle le résultat : en cas de doute (aucune source, liste vide, chute du nombre d'experts,
  experts sans téléphone), la liste précédente est conservée et une ALERTE est écrite dans report.md.
- Si le lien ou la date change, incrémente la version de content.json et note le changement.

Usage : python ofac_experts.py [--pdf fichier.pdf] [--dry-run] [--out liste-complete.json]
"""
import datetime, json, re, sys, tempfile, urllib.parse, urllib.request

UA = "Mozilla/5.0 (compatible; quick-ame-content-update)"
BASE = "https://www.bazl.admin.ch"
# Pages où l'OFAC publie la liste (EN, DE, FR). Si toutes disparaissent, on parcourt les pages
# d'accueil de la section aéromédicale (AMS) et toutes leurs sous-pages pour retrouver le PDF.
PAGES = [
    BASE + "/en/aemc-ame-en", BASE + "/de/aemc-ame-de", BASE + "/fr/aemc-ame-fr",
    BASE + "/en/minimum-requirements-medical-certificate", BASE + "/en/faq-medical-certificate",
]
HUBS = [BASE + "/en/ams-en", BASE + "/de/ams-de", BASE + "/fr/ams-fr", BASE + "/it/ams-it"]
LINK_RE = re.compile(r'href="([^"]*Fachexperten[^"]*\.pdf[^"]*)"', re.I)
STAND_RE = re.compile(r"Stand:\s*(\d{1,2})\.(\d{1,2})\.(\d{4})")
PHONE_RE = re.compile(r"^\+?[\d ]{9,}$")
SECTIONS = [  # (clé, mot dans le titre de section)
    ("ophtalmologie", "Ophthalmolog"), ("orl", "ORL"), ("orl", "HNO"), ("neurologie", "Neurolog"),
    ("pneumologie", "Pneumolog"), ("psychiatrie", "Psychiatr"), ("psychologie", "Psycholog"),
    ("cardiologie", "Kardiolog"), ("nephrologie", "Nephrolog"), ("endocrinologie", "Endokrinolog"),
]
AMS = {
    "phone": "+41 58 465 91 65", "email": "ams@bazl.admin.ch",
    "source": BASE + "/fr/aemc-ame-fr",
}

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def discover(previous_url):
    """Renvoie (liens trouvés, erreurs). Liens triés du plus récent au plus ancien (date dans le nom)."""
    found, errors, seen = [], [], set()
    def scan(page):
        seen.add(page)
        try:
            html = get(page).decode("utf-8", "replace")
        except Exception as e:
            errors.append(f"page {page} illisible ({e})")
            return ""
        for href in LINK_RE.findall(html):
            url = urllib.parse.urljoin(BASE, href.replace("&amp;", "&"))
            if url not in found:
                found.append(url)
        return html
    for page in PAGES:
        scan(page)
    if not found:  # secours : toutes les sous-pages de la section AMS
        for hub in HUBS:
            html = scan(hub)
            for href in re.findall(r'href="(/(?:en|de|fr|it)/[^"#?]+)"', html):
                url = BASE + href
                if url not in seen and len(seen) < 80:
                    scan(url)
    def date_key(u):
        m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", urllib.parse.unquote(u))
        return (m.group(3), m.group(2), m.group(1)) if m else ("0",)
    found.sort(key=date_key, reverse=True)
    if previous_url and previous_url not in found:
        found.append(previous_url)  # dernier recours : l'adresse déjà connue
    return found, errors

def parse(path):
    import pdfplumber
    lines = []  # (page, top, [(x0, text)])
    with pdfplumber.open(path) as pdf:
        for pi, page in enumerate(pdf.pages):
            rows = {}
            for w in page.extract_words():
                rows.setdefault(round(w["top"]), []).append((w["x0"], w["text"]))
            for top in sorted(rows):
                lines.append((pi, top, sorted(rows[top])))
    text = "\n".join(" ".join(t for _, t in ws) for _, _, ws in lines)
    m = STAND_RE.search(text)
    stand = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None

    entries, warnings = [], []
    section, chief, cols, block = None, False, None, []

    def flush():
        if section and cols and block:
            entries.extend(records(block, cols, section, chief, warnings))

    for pi, top, ws in lines:
        joined = " ".join(t for _, t in ws)
        first = ws[0][1]
        if first in ("Ort", "Name") and any(t == "Telefon" for _, t in ws):
            flush(); block = []
            xs = {t: x for x, t in ws}
            cols = {"name": xs.get("Name", 0) - 2, "addr": xs["Adresse"] - 2, "tel": xs["Telefon"] - 2}
            continue
        if re.match(r"^(Ober)?[Ee]xpert(e|en|in)\b", first) or first in ("Chefarzt/Stellvertreterin", "Inspektorat"):
            flush(); block, cols = [], None
            chief = first.startswith("Ober")
            section = next((k for k, w in SECTIONS if w.lower() in joined.lower()), None)
            if section is None and first not in ("Chefarzt/Stellvertreterin", "Inspektorat"):
                warnings.append(f"section inconnue : « {joined} »")
            label = joined
            continue
        if joined.startswith("Stand:") or re.fullmatch(r"\d/\d", joined) or not cols:
            continue
        block.append((pi, top, ws))
    flush()
    return {"stand": stand, "entries": entries, "warnings": warnings}

def records(block, cols, section, chief, warnings):
    """Regroupe les lignes d'une section en experts : chaque ligne va au numéro de téléphone le plus proche."""
    anchors = []
    for i, (pi, top, ws) in enumerate(block):
        tel = " ".join(t for x, t in ws if x >= cols["tel"])
        if PHONE_RE.match(tel):
            anchors.append(i)
    if not anchors:
        warnings.append(f"section {section} : aucun téléphone lu")
        return []
    groups = {a: [] for a in anchors}
    for i, (pi, top, ws) in enumerate(block):
        best = min(anchors, key=lambda a: (block[a][0] != pi, abs(block[a][1] - top), a))
        groups[best].append(block[i])
    out = []
    for a in anchors:
        city, name, addr, email = [], [], [], None
        tel = " ".join(t for x, t in block[a][2] if x >= cols["tel"])
        for pi, top, ws in groups[a]:
            c = [t for x, t in ws if x < cols["name"]]
            n = [t for x, t in ws if cols["name"] <= x < cols["addr"]]
            ad = [t for x, t in ws if cols["addr"] <= x < cols["tel"]]
            if c: city.append(" ".join(c))
            if n: name.append(" ".join(n))
            if ad:
                s = " ".join(ad)
                if "@" in s: email = s
                else: addr.append(s)
        e = {
            "section": section, "chief": chief,
            "name": " ".join(name), "city": " ".join(city),
            "address": addr, "phone": tel,
        }
        if email: e["email"] = email
        if not e["name"]:
            warnings.append(f"section {section} : expert sans nom (tél. {tel})")
        out.append(e)
    return out

def ch_phone(local):
    d = re.sub(r"\D", "", local)
    return "+41 " + " ".join([d[1:3], d[3:6], d[6:8], d[8:10]]) if len(d) == 10 and d.startswith("0") else local

def build(parsed, url):
    today = datetime.date.today().isoformat()
    items = []
    for e in parsed["entries"]:
        slug = re.sub(r"[^a-z0-9]+", "-", (e["section"] + " " + e["name"]).lower()).strip("-")
        item = {"id": slug, **e, "phoneIntl": ch_phone(e["phone"])}
        items.append(item)
    return {
        "source": "OFAC, Liste Medizinische Fachexperten / experts médicaux",
        "sourceURL": url, "pages": [BASE + "/fr/aemc-ame-fr", BASE + "/de/aemc-ame-de", BASE + "/en/aemc-ame-en"], "stand": parsed["stand"], "checkedAt": today,
        "ams": AMS, "entries": items,
    }

def check(new, old):
    """Problèmes qui empêchent de remplacer l'ancienne liste."""
    problems = []
    n = len(new["entries"])
    if n == 0:
        problems.append("aucun expert lu dans le PDF")
    if old and n < 0.7 * len(old.get("entries", [])):
        problems.append(f"nombre d'experts en forte baisse ({len(old['entries'])} → {n})")
    missing = [e["name"] or "?" for e in new["entries"] if not PHONE_RE.match(e["phone"]) or not e["name"]]
    if missing:
        problems.append("experts incomplets : " + ", ".join(missing))
    if not new["stand"]:
        problems.append("date « Stand » introuvable")
    return problems

def bump(content, note):
    today = datetime.date.today().isoformat()
    y, m = today[:4], today[5:7]
    v = content["version"].split(".")
    n = int(v[2]) + 1 if v[:2] == [y, m] else 1
    content["version"] = f"{y}.{m}.{n}"
    content["publishedAt"] = today
    content["changelog"].insert(0, f"{content['version']} : {note}")

def main(argv):
    dry = "--dry-run" in argv
    pdf_arg = argv[argv.index("--pdf") + 1] if "--pdf" in argv else None
    out_arg = argv[argv.index("--out") + 1] if "--out" in argv else None
    content = json.load(open("content.json", encoding="utf-8"))
    old = content.get("experts")
    report = []
    if pdf_arg:
        candidates, errors, files = [pdf_arg], [], {pdf_arg: pdf_arg}
    else:
        candidates, errors = discover(old and old.get("sourceURL"))
        files = {}
    parsed = url = None
    for c in candidates:
        try:
            path = files.get(c)
            if path is None:
                data = get(c)
                if not data.startswith(b"%PDF"):
                    raise ValueError("pas un PDF")
                path = tempfile.mktemp(suffix=".pdf")
                open(path, "wb").write(data)
            parsed, url = parse(path), c
            break
        except Exception as e:
            errors.append(f"{c} : {e}")
    if parsed is None:
        report += ["## ⚠️ ALERTE : liste OFAC des experts introuvable",
                   "Aucune page ni adresse de secours n'a donné le PDF. La liste précédente reste dans l'app "
                   f"(état {old and old.get('stand')}).", *[f"- {e}" for e in errors],
                   "", "À faire : trouver la nouvelle adresse sur bazl.admin.ch et l'indiquer à Claude."]
    else:
        new = build(parsed, url)
        problems = check(new, old)
        if problems:
            report += ["## ⚠️ ALERTE : liste OFAC des experts non mise à jour",
                       f"Source lue : {url}", *[f"- {p}" for p in problems + parsed["warnings"]],
                       "La liste précédente est conservée. À relire avec Claude."]
        else:
            if out_arg:  # liste complète : fichier local pour la version personnelle, jamais dans ce dépôt
                json.dump(new, open(out_arg, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                print(f"Liste complète écrite dans {out_arg} ({len(new['entries'])} experts).")
            n_experts = len(new["entries"])
            new = {**new, "entries": []}  # public : lien et date seulement
            same = old and not old.get("entries") and old.get("stand") == new["stand"] and old.get("sourceURL") == url
            if parsed["warnings"]:
                report += ["## Liste OFAC des experts : avertissements", *[f"- {w}" for w in parsed["warnings"]]]
            if errors:
                report += ["## Liste OFAC des experts : source principale indisponible, secours utilisé",
                           *[f"- {e}" for e in errors], f"- Source utilisée : {url}"]
            if same:
                old["checkedAt"] = new["checkedAt"]
                old["sourceURL"] = url
                print(f"Liste OFAC des experts inchangée ({n_experts} experts, état {new['stand']}).")
            else:
                content["experts"] = new
                bump(content, f"lien vers la liste OFAC des experts médicaux mis à jour (état {new['stand']}).")
                report += ["## Liste OFAC des experts : nouvelle version publiée par l'OFAC",
                           f"- État {old and old.get('stand')} → **{new['stand']}**, {n_experts} experts (lien seulement dans l'app publique).",
                           "- Version personnelle : relancer en local avec --out pour rafraîchir la liste complète.",
                           f"- Source : {url}"]
    if report:
        print("\n".join(report))
        with open("report.md", "a", encoding="utf-8") as r:
            r.write("\n".join([""] + report) + "\n")
    if not dry:
        json.dump(content, open("content.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return 1 if any(l.startswith("## ⚠️") for l in report) else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
