"""Extracts tmux, which Terminus-2 drives, and the libraries it needs from
Debian 12's packages for the image's CPU, checked against their SHA-256 hashes.
Extracting a package needs no emulation of that CPU, unlike `apt-get install`.
Usage: python3 install_tmux.py <amd64|arm64> <folder>"""

import hashlib
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

POOL = "https://deb.debian.org/debian/pool/main"
PACKAGES = {
    "arm64": [
        ("t/tmux/tmux_3.3a-3_arm64.deb",
         "bbf91233312841253fb0c79c28d28d08680d23056674b4499aac14bd4831ac28"),
        ("libe/libevent/libevent-core-2.1-7_2.1.12-stable-8_arm64.deb",
         "b2ffdb6e02105a89fb1f306a6736be3cd302cdb225dc6d48f2e623baaf123efe"),
        ("libu/libutempter/libutempter0_1.2.1-3_arm64.deb",
         "7e637ec93daa487f5729640da48a059f4c960dbf6d56d53a711e3200e0b8b4b7"),
    ],
    "amd64": [
        ("t/tmux/tmux_3.3a-3_amd64.deb",
         "6bd1558face5e145d66d72c9557cbc7ff5ad66701e94dcd568e6daf081269018"),
        ("libe/libevent/libevent-core-2.1-7_2.1.12-stable-8_amd64.deb",
         "4cebf4a24fb222ddbc5569df9960c5ff2da8b7ed71a02e13c79a59dcaf3b518a"),
        ("libu/libutempter/libutempter0_1.2.1-3_amd64.deb",
         "e2bf3c7fb0ebd7d7966166d98320767adcd35a6d1eabc32220d8219c9efb1c0f"),
    ],
}


def main():
    arch, folder = sys.argv[1:]
    with tempfile.TemporaryDirectory() as tmp:
        for path, sha256 in PACKAGES[arch]:
            deb = Path(tmp, Path(path).name)
            urllib.request.urlretrieve(f"{POOL}/{path}", deb)
            digest = hashlib.sha256(deb.read_bytes()).hexdigest()
            if digest != sha256:
                sys.exit(f"{deb.name}: SHA-256 {digest}, expected {sha256}")
            subprocess.run(["dpkg-deb", "-x", deb, folder], check=True)
    print(f"Extracted tmux for {arch} to {folder}")


if __name__ == "__main__":
    main()
