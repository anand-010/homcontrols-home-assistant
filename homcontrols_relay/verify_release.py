"""Verify the signed Homcontrols app payload before package installation."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

PIN="65ff3b3503b69b1aee136dc536725ad48be127405cbd052c5e6fbfad0d5de7e4"
VERSION="0.1.12"
FILES={"app.py","home.py","entities.py","extended.py","install_binaries.py","assets.json","config.yaml",
       "Cloud.Caddyfile","requirements.lock","verify_release.py","THIRD-PARTY-NOTICES.txt","LICENSE","Dockerfile"}


def verify(image=False):
    if hashlib.sha256(Path("release.pem").read_bytes()).hexdigest()!=PIN:
        raise ValueError("Unexpected release public key")
    subprocess.run(["openssl","pkeyutl","-verify","-rawin","-pubin","-inkey","release.pem",
                    "-sigfile","release.sig","-in","release.json"],check=True)
    manifest=json.loads(Path("release.json").read_bytes())
    if (manifest["version"]!=VERSION or manifest["product"]!="homcontrols_relay"
            or set(manifest["files"])!=FILES):
        raise ValueError("Wrong release")
    for name,expected in manifest["files"].items():
        if image and name=="Dockerfile":
            continue  # Docker has already consumed its build instructions.
        path=Path(name)
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError("Release mismatch for "+name)
    print("Homcontrols",VERSION,"verified")


if __name__=="__main__":
    verify(image=sys.argv[1:]==["--image"])
