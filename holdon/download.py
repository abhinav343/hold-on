"""Fetch the two public datasets into data/raw (about 52 MB). Both are CC BY 4.0."""
import hashlib
import os
import urllib.request
import zipfile

from .data import RAW

FILES = [
    ("ha4m", "HA4M-THMS.zip", "https://zenodo.org/api/records/18363094/files/HA4M-THMS.zip/content",
     "68a91a6e5efa8eee4c81758baff8b1d7"),
    ("dresden", "bids_data.zip", "https://ndownloader.figshare.com/files/61467760", "2a173adbecf4d95dd84efee03e4c8aa8"),
]

if __name__ == "__main__":
    for folder, name, url, md5 in FILES:
        where = os.path.join(RAW, folder)
        path = os.path.join(where, name)
        os.makedirs(where, exist_ok=True)
        if not os.path.exists(path):
            print("Downloading", name)
            urllib.request.urlretrieve(url, path)
        if hashlib.md5(open(path, "rb").read()).hexdigest() != md5:
            raise SystemExit(f"{name} is not the file this study used. Delete it and try again.")
        with zipfile.ZipFile(path) as z:
            z.extractall(where)
    print("Ready. Next: python -m holdon.study dev")
