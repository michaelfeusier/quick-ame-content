# quick-ame-content

Contenu public de l'app Quick AME (aide pour médecins examinateurs aéronautiques, Suisse).
Aucune donnée de patient ici.

- `content.json` : fiches Part-MED / ATCO.MED, validités, vaccins, liens. Chaque règle cite sa source et sa date.
- `sources.json` : sources officielles surveillées (EASA Easy Access Rules Aircrew et ATCOs, EUR-Lex 2015/340 et 1178/2011) et dernière révision vue.
- Le 1er de chaque mois, `check-sources.yml` détecte une nouvelle révision et ouvre une issue de relecture. Le contenu n'est jamais modifié automatiquement : un AME relit avant publication.
- À chaque modification de `content.json`, `publish.yml` signe le paquet (Ed25519) et met à jour `manifest.json`, que l'app télécharge et vérifie.

Résumés non officiels : seul le texte publié par l'EASA et l'UE fait foi.
