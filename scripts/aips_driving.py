"""Index suisse « conduite et machines » à partir des informations professionnelles (AIPS, Refdata).

1. Télécharge l'export AIPS (download.swissmedicinfo.ch) en validant le formulaire « Continue Download? »
   (conditions d'utilisation Refdata : https://www.refdata.ch/de/terms-of-use-aips-sai, acceptées par le
   propriétaire du dépôt le 2026-12-09).
2. L'export (XML, format de 2025) ne contient que des liens : chaque information professionnelle humaine
   (SmPC) est lue en HTML, en français et en allemand, avec une pause entre les requêtes.
3. Extrait la rubrique « Effet sur l'aptitude à la conduite et l'utilisation de machines » /
   « Wirkung auf die Fahrtüchtigkeit und auf das Bedienen von Maschinen », les principes actifs et le code ATC.
4. Regroupe par code ATC (sinon par principes actifs) et écrit content.json["drivingIndex"].

Bibliothèque standard seulement. Usage :
    python scripts/aips_driving.py [--zip export.zip] [--cache /tmp/aips-cache.json] [--limit N]
"""
import argparse, collections, concurrent.futures, datetime, html, http.cookiejar, io, json, re, sys, threading, time
import difflib, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET

DOWNLOAD = "https://download.swissmedicinfo.ch/"
NS = {"m": "https://simisinfo.refdata.ch/MedicinalDocuments/1.0/"}
UA = "QuickAME-content/1.0 (+https://github.com/michaelfeusier)"
PAUSE = 0.15          # secondes entre deux requêtes, par fil
WORKERS = 4
MAX_TEXT = 1200

def download_zip():
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    op.addheaders = [("User-Agent", UA)]
    page = op.open(DOWNLOAD, timeout=60).read().decode("utf-8", "replace")
    fields = {k: re.search(r'id="%s" value="([^"]*)"' % k, page).group(1)
              for k in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")}
    fields["ctl00$MainContent$BtnYes"] = "Yes"
    data = urllib.parse.urlencode(fields).encode()
    r = op.open(DOWNLOAD, data=data, timeout=600)
    body = r.read()
    if not body.startswith(b"PK"):
        raise SystemExit("AIPS : la réponse n'est pas un zip (formulaire modifié ?)")
    return body

def documents(zbytes):
    """(nom du produit, url HTML fr, url HTML de) pour chaque information professionnelle humaine."""
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    name = next(n for n in z.namelist() if n.lower().endswith(".xml"))
    root = ET.fromstring(z.read(name))
    out = []
    for b in root.findall("m:MedicinalDocumentsBundle", NS):
        if b.findtext("m:Domain", namespaces=NS) != "Human" or b.findtext("m:Type", namespaces=NS) != "SmPC":
            continue
        doc = {}
        for d in b.findall("m:AttachedDocument", NS):
            lang = d.findtext("m:Language", namespaces=NS)
            for ref in d.findall("m:DocumentReference", NS):
                if ref.findtext("m:ContentType", namespaces=NS) == "text/html":
                    doc[lang] = (d.findtext("m:Description", namespaces=NS) or "", ref.findtext("m:Url", namespaces=NS))
        if "fr" in doc or "de" in doc:
            out.append({"product": (doc.get("fr") or doc.get("de"))[0],
                        "fr": doc.get("fr", (None, None))[1], "de": doc.get("de", (None, None))[1]})
    return out

BLOCK = re.compile(r"<(?:/?(?:p|br|div|td|tr|li|h\d|table|tbody|thead)\b)[^>]*>", re.I)
def clean(s):
    s = BLOCK.sub(" ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", html.unescape(s)).replace(" .", ".").replace(" ,", ",").strip()

SECTION = re.compile(r'(<p[^>]*id="section\d+"[^>]*>.*?</p>)', re.S)
def parse(page, lang):
    parts = SECTION.split(page)
    secs = [(clean(parts[i]), clean(parts[i + 1])) for i in range(1, len(parts), 2)]
    drive = comp = None
    for title, body in secs:
        if drive is None and re.search(r"conduite|Fahrtüchtigkeit|Fahrtüchtig", title, re.I):
            drive = body
        if comp is None and re.match(r"(Composition|Zusammensetzung)", title, re.I):
            comp = body
    subs = []
    if comp:
        m = re.search(r"(?:Principes? actifs?|Wirkstoffe?|Wirkstoff\(e\))\s*:?\s*(.*?)(?:\s(?:Excipients?|Hilfsstoffe?)\b|$)", comp, re.S)
        if m:
            act = m.group(1)
            while re.search(r"\([^()]*\)", act):
                act = re.sub(r"\([^()]*\)", "", act)
            act = re.split(r"\.\s|\s(?:ut|als|sous forme|corresp|entspr|équivalant|correspondant)\b", act, 1)[0]
            for x in re.split(r"[;,:]|\s(?:et|und)\s", act):
                x = re.sub(r"\s+", " ", re.sub(r"\d.*$", "", x)).strip(" .)(").lower()
                if 3 <= len(x) <= 40 and len(x.split()) <= 4:
                    subs.append(x)
    atc = re.findall(r"\b[A-Z]\d\d[A-Z]{2}\d\d\b", clean(page))
    return {"drive": drive, "subs": subs[:6], "atc": atc[0] if atc else None}

_local = threading.local()
def fetch(url):
    time.sleep(PAUSE)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None

def shorten(t):
    if not t or len(t) <= MAX_TEXT:
        return t
    cut = t[:MAX_TEXT]
    dot = cut.rfind(". ")
    return (cut[:dot + 1] if dot > MAX_TEXT * 0.6 else cut.rsplit(" ", 1)[0]) + " …"

def stem(s):
    """DCI latine → forme courte pour la recherche (« zolpidemi tartras » → « zolpidem »)."""
    w = s.split()[0]
    if w.endswith("ium"):
        return None
    for suf in ("um", "i", "is"):
        if w.endswith(suf) and len(w) - len(suf) >= 5:
            return w[: -len(suf)]
    return None

# Excipients courants qui se glissent parfois dans « Principes actifs » quand la notice est mal balisée.
EXCIPIENT = re.compile(r"povidon|crospovidon|stéarate|stearat|cellulos|lactos|amidon|stärke|talc|titan|silic|macrogol|"
                       r"hypromellos|croscarmellos|fumarate de stéaryle|stearylfumarat|oxyde de fer|eisenoxid|glycolate|glycolat|polysorbat|parahydroxy|hydroxybenzoat")

# Formes galéniques qui suivent parfois le nom dans la notice : ce ne sont pas des principes actifs.
FORM = re.compile(r"comprim|tablett|kapsel|capsule|libération|retard|lösung|solution|inject|sirop|sirup|gouttes|tropfen")

# Phrases de notice prises à tort pour un principe actif (« chaque flacon contient », « acide cyclopropyl- »).
NOISE = re.compile(r"contient|enthält|enthalten|\bchaque\b|\bjede[rs]?\b|-$")

def actives(subs):
    return [x for x in subs if not EXCIPIENT.search(x) and not FORM.search(x) and not NOISE.search(x)]

# Sels et formes : on les retire pour afficher le nom courant du principe actif (« tartrate de zolpidem » → « zolpidem »).
SALT_FR = re.compile(r"^(?:(?:di|hémi|mono)?(?:chlorhydrate|bromhydrate|hydrogénotartrate|tartrate|maléate|bésilate|mésilate|"
                     r"succinate|fumarate|citrate|sulfate|phosphate|acétate|tosilate|oxalate|lactate|gluconate|valérate|"
                     r"propionate|dipropionate|furoate|pivalate|nitrate|benzoate|embonate|hyclate|malate|camsilate|"
                     r"édisilate|napadisilate|hydrobromure|bromure|chlorure|iodure)\s+(?:de\s+|d['’]))+")
SALT_TAIL = re.compile(r"\s+(?:sodique|disodique|potassique|calcique|magnésique|monosodique|monohydraté|dihydraté|trihydraté|"
                       r"hémihydraté|sesquihydraté|anhydre|base|hydrochlorid|hydrochloridum|tartras|maleas|natricum|"
                       r"kalicum|calcicum)$")

def common_name(s):
    """Nom courant, en minuscules, d'un principe actif tel qu'écrit dans la notice."""
    n = s.strip().lower()
    n = SALT_FR.sub("", n)
    for _ in range(2):
        n = SALT_TAIL.sub("", n)
    n = re.sub(r"^(?:le|la|les)\s+|^l['’]", "", n.strip(" *[]"))
    w = n.split()
    if w and w[0].endswith("ii") and len(w[0]) >= 7:      # « rocuronii bromidum » → « rocuronium »
        return w[0][:-1] + "um"
    if w and w[0].endswith("ium"):                          # « rocuronium », « magnesium » : déjà le nom courant
        return w[0] if len(w) > 1 and re.search(r"(?:um|as|is)$", w[-1]) else n
    # DCI latine (« zolpidemi tartras », « metolazonum ») : forme courte.
    if w and re.search(r"(?:um|i|is)$", w[0]) and (len(w) == 1 or re.search(r"(?:as|um|is|ium)$", w[-1])):
        st = stem(n)
        if st:
            return st
    return n

def strip_accents(s):
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")

def dedupe_names(names, counts):
    """Retire les variantes d'une lettre près d'un nom plus fréquent (fautes de frappe des notices :
    « metforminee », « melatonimum »)."""
    keep = []
    for n in names:
        twin = any(m != n and counts[m] > counts[n] and abs(len(m) - len(n)) <= 1 and len(n) >= 6
                   and difflib.SequenceMatcher(None, m, n).ratio() >= 0.9 for m in names)
        if not twin:
            keep.append(n)
    return keep

def product_name(desc):
    n = re.split(r"®|,|\s(?:comprimés?|gélules?|solution|sirop|capsules?|Filmtabletten|Tabletten|Kapseln)\b", desc, 1, flags=re.I)[0]
    return re.sub(r"\s+", " ", n).strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip"); ap.add_argument("--cache"); ap.add_argument("--limit", type=int)
    ap.add_argument("--content", default="content.json")
    a = ap.parse_args()
    zbytes = open(a.zip, "rb").read() if a.zip else download_zip()
    docs = documents(zbytes)
    if a.limit:
        docs = docs[: a.limit]
    cache = {}
    if a.cache:
        try: cache = json.load(open(a.cache, encoding="utf-8"))
        except (OSError, ValueError): cache = {}
    jobs = [(d[l], l) for d in docs for l in ("fr", "de") if d.get(l) and d[l] not in cache]
    print(f"AIPS : {len(docs)} informations professionnelles, {len(jobs)} pages à lire", file=sys.stderr)
    def work(job):
        url, lang = job
        page = fetch(url)
        return url, (parse(page, lang) if page else None)
    done = 0
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        for url, res in ex.map(work, jobs):
            if res is not None:
                cache[url] = res
            done += 1
            if done % 500 == 0:
                print(f"  {done}/{len(jobs)}", file=sys.stderr)
    if a.cache:
        live = {u for d in docs for u in (d.get("fr"), d.get("de")) if u}
        json.dump({u: v for u, v in cache.items() if u in live}, open(a.cache, "w", encoding="utf-8"))

    groups = collections.defaultdict(list)
    for d in docs:
        fr, de = cache.get(d.get("fr")), cache.get(d.get("de"))
        if not fr and not de:
            continue
        atc = (fr or {}).get("atc") or (de or {}).get("atc")
        subs_fr = actives((fr or {}).get("subs") or [])
        subs_de = actives((de or {}).get("subs") or [])
        key = atc or " + ".join(sorted(subs_fr or subs_de))
        if not key or not ((fr or {}).get("drive") or (de or {}).get("drive")):
            continue
        groups[key].append({"product": product_name(d["product"]), "url": d.get("fr") or d.get("de"),
                            "subsFr": subs_fr, "subsDe": subs_de, "atc": atc,
                            "fr": (fr or {}).get("drive"), "de": (de or {}).get("drive")})
    entries = []
    for key, items in groups.items():
        fr_count = collections.Counter(i["fr"] for i in items if i["fr"])
        de_count = collections.Counter(i["de"] for i in items if i["de"])
        subs_count = collections.Counter(tuple(i["subsFr"] or i["subsDe"]) for i in items if i["subsFr"] or i["subsDe"])
        main_subs = list(subs_count.most_common(1)[0][0]) if subs_count else []
        names = []
        name_count = collections.Counter()
        for i in items:
            for s in i["subsFr"] + i["subsDe"]:
                for n in (s, stem(s), common_name(s)):
                    if n:
                        name_count[n] += 1
                        if n not in names:
                            names.append(n)
        names = dedupe_names(names, name_count)
        # Libellé affiché : DCI française courante du principe actif principal (combinaisons : « a + b »).
        fr_subs = collections.Counter(tuple(i["subsFr"]) for i in items if i["subsFr"])
        label_src = list(fr_subs.most_common(1)[0][0]) if fr_subs else main_subs
        parts = list(dict.fromkeys(c for c in (common_name(x) for x in label_src)
                                   if c and not re.search(r"flacon|poudre|agent d|^eau$|^inhibiteur de", c)))
        # Préférer la forme française quand on n'a que la racine latine (« metformin » → « metformine »).
        french = {}
        for n in names:
            c = common_name(n)
            if c:
                french.setdefault(strip_accents(c), c)
        parts = [french.get(strip_accents(x) + "e", x) if " " not in x else x for x in parts]
        label = (" + ".join(parts[:3]) + (" + …" if len(parts) > 3 else "")) or None
        fr_text = fr_count.most_common(1)[0][0] if fr_count else None
        ref = next((i for i in items if i["fr"] == fr_text), items[0])
        products = []
        for i in items:
            if i["product"] and i["product"] not in products:
                products.append(i["product"])
        if not names:
            continue
        entries.append({"id": " + ".join(main_subs) if main_subs else key, "label": label, "names": names[:12],
                        "atc": items[0]["atc"], "products": products[:8],
                        "fr": shorten(fr_text), "de": shorten(de_count.most_common(1)[0][0] if de_count else None),
                        "url": ref["url"]})
    entries.sort(key=lambda e: e["id"])
    content = json.load(open(a.content, encoding="utf-8"))
    content["drivingIndex"] = {"source": "AIPS (Refdata), informations professionnelles suisses",
                               "sourceURL": "https://www.swissmedicinfo.ch/",
                               "date": datetime.date.today().isoformat(), "entries": entries}
    json.dump(content, open(a.content, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    msg = f"- Index suisse « conduite et machines » (AIPS) : {len(entries)} principes actifs, {len(docs)} notices.\n"
    print(msg, end="", file=sys.stderr)
    with open("report.md", "a", encoding="utf-8") as r:
        r.write(msg)

if __name__ == "__main__":
    main()
