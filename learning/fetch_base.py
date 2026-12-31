"""Download pinned public Qwen weights and tokenizer into the ignored local model directory."""
from pathlib import Path
import hashlib
import requests

REV = "c1899de289a04d12100db370d81485cdf75e47ca"
BASE = Path(__file__).resolve().parents[1] / "data/models/Qwen3-0.6B"


def fetch():
    BASE.mkdir(parents=True, exist_ok=True)
    api = "https://huggingface.co/api/models/Qwen/Qwen3-0.6B/revision/"
    r = requests.get(api + REV + "?blobs=true", timeout=40)
    r.raise_for_status()
    for item in r.json()["siblings"]:
        name = item["rfilename"]
        if name in (".gitattributes", "README.md"):
            continue
        path = BASE / name
        if path.is_file() and path.stat().st_size == item["size"]:
            continue
        tmp = path.with_suffix(".part")
        print(name, item["size"], flush=True)
        url = f"https://huggingface.co/Qwen/Qwen3-0.6B/resolve/{REV}/{name}"
        with requests.get(url, stream=True, timeout=90) as res:
            res.raise_for_status()
            with tmp.open("wb") as out:
                for chunk in res.iter_content(1024*1024):
                    out.write(chunk)
        if tmp.stat().st_size != item["size"]:
            raise ValueError("Incomplete file")
        if "lfs" in item:
            with tmp.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != item["lfs"]["sha256"]:
                    raise ValueError("Checksum mismatch")
        tmp.replace(path)


if __name__ == "__main__":
    fetch()
