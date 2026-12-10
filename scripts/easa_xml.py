"""Extrait les paragraphes Part-MED / ATCO.MED d'un export XML « Easy Access Rules » de l'EASA.

Format (flat OPC Word) : er:document/er:toc contient un er:topic par paragraphe
(attributs source-title, ERulesId, TypeOfContent, RegulatorySource, ApplicabilityDate,
ParentIR, sdt-id). Le texte est dans le bloc w:sdt du corps dont w:id == sdt-id.

Usage : python easa_xml.py <fichier.xml|.zip> <sortie.json> <préfixe>[,<préfixe>...]
  ex. préfixes « MED. », « ATCO.MED. » ou « ARA.MED. »
"""
import hashlib, json, re, sys, zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CODE_RE = re.compile(r"^((?:(?:AMC|GM)\d*\s+)?(?:ATCO\.|ARA\.)?MED\.(?:[A-Z](?:\.\d{3})?|\d{3})(?:\s*;?\s*\([a-z0-9]+\))*)\s*(.*)$")

def local(tag):
    return tag.rsplit("}", 1)[-1]

def attr(el, name):
    for k, v in el.attrib.items():
        if local(k) == name:
            return v
    return None

def para_text(p):
    out = []
    for el in p.iter():
        t = local(el.tag)
        if t == "t" and el.text:
            out.append(el.text)
        elif t == "tab":
            out.append(" ")
        elif t == "br":
            out.append("\n")
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()

def block_text(el, lines):
    for child in el:
        t = local(child.tag)
        if t == "p":
            s = para_text(child)
            if s:
                lines.append(s)
        elif t == "tbl":
            for tr in child.iter(W + "tr"):
                cells = [" ".join(filter(None, (para_text(p) for p in tc.iter(W + "p")))) for tc in tr.iter(W + "tc")]
                if any(cells):
                    lines.append(" | ".join(cells))
        else:
            block_text(child, lines)

def load_root(path):
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".xml"))
            return ET.fromstring(z.read(name))
    return ET.parse(path).getroot()

def extract(path, prefixes):
    root = load_root(path)
    doc = next(el for el in root.iter() if local(el.tag) == "document" and attr(el, "pub-time") is not None)
    pub_time = attr(doc, "pub-time")
    topics = [el for el in doc.iter() if local(el.tag) == "topic"]
    # Index des blocs de texte par identifiant w:sdt.
    sdts = {}
    for sdt in root.iter(W + "sdt"):
        pr = sdt.find(W + "sdtPr")
        idel = pr.find(W + "id") if pr is not None else None
        content = sdt.find(W + "sdtContent")
        if idel is not None and content is not None:
            sdts[idel.get(W + "val")] = content
    paras = []
    for tp in topics:
        title = (attr(tp, "source-title") or "").strip()
        m = CODE_RE.match(title)
        if not m:
            continue
        code = re.sub(r"\s+", " ", m.group(1)).strip()
        base = re.sub(r"^(?:AMC|GM)\d*\s+", "", code)
        if not any(base.startswith(p) for p in prefixes):
            continue
        lines = []
        content = sdts.get(attr(tp, "sdt-id") or "")
        if content is not None:
            block_text(content, lines)
        # Les premières lignes répètent titre et source réglementaire : on les retire.
        while lines and (lines[0] == title or lines[0].startswith(code) or lines[0].startswith("Regulation") or lines[0].startswith("ED Decision")):
            lines.pop(0)
        text = "\n".join(lines)
        paras.append({
            "code": code,
            "title": m.group(2).strip() or title,
            "kind": (attr(tp, "TypeOfContent") or "").split(" ")[0],
            "parent": attr(tp, "ParentIR"),
            "regulatorySource": attr(tp, "RegulatorySource"),
            "applicabilityDate": attr(tp, "ApplicabilityDate"),
            "erulesId": attr(tp, "ERulesId"),
            "text": text,
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
        })
    return {"pubTime": pub_time, "paragraphs": paras}

if __name__ == "__main__":
    src, out, prefixes = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    data = extract(src, prefixes)
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{out}: {len(data['paragraphs'])} paragraphes, pub-time {data['pubTime']}")
