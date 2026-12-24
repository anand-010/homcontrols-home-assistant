"""Install only named files from digest-pinned upstream Linux archives."""
import hashlib
import json
import platform
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def install(root, applications):
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
    manifest = json.loads((root / "assets.json").read_text())
    for package, binary in applications:
        asset = manifest[package]
        url = asset["url"].format(arch=arch)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "release"
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(url, timeout=90) as src, archive.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    break
                except (OSError, urllib.error.URLError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
            h = hashlib.sha256()
            with archive.open("rb") as f:
                for chunk in iter(lambda: f.read(1024*1024), b""):
                    h.update(chunk)
            if h.hexdigest() != asset[arch]:
                raise ValueError("Release checksum failed for " + binary)
            (root / "licenses").mkdir(exist_ok=True)
            with tarfile.open(archive, "r:gz") as bundle:
                for member in bundle.getmembers():
                    name = Path(member.name).name
                    if not member.isfile():
                        continue
                    if name == binary:
                        path = root / (binary+".installing")
                    elif name.upper().startswith(("LICENSE", "NOTICE", "COPYING")):
                        path = root / "licenses" / (package + "-" + name)
                    else:
                        continue
                    with path.open("wb") as f:
                        shutil.copyfileobj(bundle.extractfile(member), f)
                staged = root / (binary+".installing")
                staged.chmod(0o755)
                staged.replace(root / binary)


if __name__ == "__main__":
    install(Path(__file__).resolve().parent,
            [("frp", "frps"), ("traefik", "traefik")] if sys.argv[1] == "worker"
            else [("frp", "frpc"), ("caddy", "caddy")])
