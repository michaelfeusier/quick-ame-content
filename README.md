# quick-ame-content

Contenu public de l'app Quick AME (aide pour médecins examinateurs aéronautiques, Suisse).
Aucune donnée de patient ici.

- `content.json` : fiches Part-MED / ATCO.MED, texte officiel EASA (Part-MED, Part-ARA.MED, ATCO.MED), validités, vaccins, liens, lien vers la liste OFAC des experts médicaux (la liste n'est pas reproduite : autorisation écrite requise). Chaque règle cite sa source et sa date.
- `sources.json` : sources officielles surveillées (EASA Easy Access Rules Aircrew et ATCOs, EUR-Lex 2015/340 et 1178/2011) et dernière révision vue.
- Chaque lundi, `check-sources.yml` met à jour le texte officiel EASA (XML des Easy Access Rules), contrôle les autres sources et ouvre une issue de relecture.
- Une fois par mois (premier lundi), `ofac_experts.py` vérifie le lien et la date de la liste OFAC des experts médicaux (PDF, non reproduite ici) et l'index AIPS.
- Sources de secours : si une page ou une adresse ne répond plus, les scripts essaient d'autres pages (autres langues, pages d'accueil de la section) et la dernière adresse connue. Si rien ne marche, le contenu précédent est conservé et l'issue est titrée « ⚠️ ALERTE », assignée au propriétaire du dépôt.
- À chaque modification de `content.json`, `publish.yml` signe le paquet (Ed25519) et met à jour `manifest.json`, que l'app télécharge et vérifie.

Résumés non officiels : seul le texte publié par l'EASA et l'UE fait foi.
