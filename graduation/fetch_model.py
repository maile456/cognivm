from pathlib import Path
from hashlib import sha256
from urllib.request import Request, urlopen
import time

MODEL = "qwen2.5-3b-instruct-q4_k_m.gguf"
REV = "7dabda4d13d513e3e842b20f0d435c732f172cbe"
URL = f"https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/{REV}/{MODEL}?download=true"
HASH = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
SIZE = 2104932768
BASE = Path("build/graduation")


def verify(path):
    h = sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != HASH:
        raise ValueError("Model checksum mismatch")
    print("SHA256 verified", HASH, flush=True)


def fetch():
    BASE.mkdir(parents=True, exist_ok=True)
    target = BASE / MODEL
    if target.exists():
        verify(target)
        return
    partial = target.with_suffix(".part")
    for attempt in range(10):
        offset = partial.stat().st_size if partial.exists() else 0
        print("offset", offset, flush=True)
        if offset == SIZE:
            break
        try:
            req = Request(
                URL,
                headers={"Range": f"bytes={offset}-", "Accept-Encoding": "identity"},
            )
            with urlopen(req, timeout=65) as r:
                if offset and not (
                    r.status == 206
                    and r.headers.get("Content-Range", "").startswith(
                        "bytes " + str(offset) + "-"
                    )
                ):
                    raise OSError("Did not honor range")
                with partial.open("ab") as out:
                    for b in iter(lambda: r.read(1 << 20), b""):
                        out.write(b)
        except (OSError, EOFError) as e:
            print(type(e).__name__, flush=True)
            time.sleep(2)
    verify(partial)
    partial.replace(target)


if __name__ == "__main__":
    fetch()
