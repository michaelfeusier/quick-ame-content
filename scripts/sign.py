"""Signe content.json et écrit manifest.json (format attendu par ContentUpdater).

Message signé : "<version>|<sha256 hex>", Ed25519.
La clé privée (32 octets, base64) vient du secret CONTENT_SIGNING_KEY.
"""
import base64, hashlib, json, os, sys

if not os.environ.get("CONTENT_SIGNING_KEY"):
    print("Clé CONTENT_SIGNING_KEY absente : signature ignorée (à créer dans les secrets du dépôt).")
    sys.exit(0)

REPO = os.environ.get("GITHUB_REPOSITORY", "michaelfeusier/quick-ame-content")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

data = open("content.json", "rb").read()
version = json.loads(data)["version"]
digest = hashlib.sha256(data).hexdigest()
key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["CONTENT_SIGNING_KEY"]))
sig = base64.b64encode(key.sign(f"{version}|{digest}".encode())).decode()
sha = os.environ.get("GITHUB_SHA", "main")
manifest = {
    "version": version,
    # URL figée sur le commit : le hash correspond toujours au fichier téléchargé.
    "packageURL": f"https://raw.githubusercontent.com/{REPO}/{sha}/content.json",
    "sha256": digest,
    "signature": sig,
}
json.dump(manifest, open("manifest.json", "w"), indent=2)
print(f"manifest.json : version {version}, sha256 {digest}")
