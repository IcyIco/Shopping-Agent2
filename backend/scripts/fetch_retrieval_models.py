"""Fetch pinned ONNX weights and tokenizers; inference never accesses the network."""
import argparse
import hashlib
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from app.retrieval.artifacts import MODELS


def matches(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as src:
        if len(digest) == 64:
            return hashlib.file_digest(src, "sha256").hexdigest() == digest
        # Hugging Face publishes a Git blob ID for non-LFS files.
        return hashlib.sha1(f"blob {path.stat().st_size}\0".encode() + src.read()).hexdigest() == digest


def fetch(root: Path, endpoint: str):
    for model, (revision, files) in MODELS.items():
        directory = root / model / revision
        directory.mkdir(parents=True, exist_ok=True)
        for name, digest in files.items():
            target = directory / Path(name).name
            if matches(target, digest):
                continue
            url = f"{endpoint.rstrip('/')}/Xenova/{model}/resolve/{revision}/{name}?download=true"
            with NamedTemporaryFile(dir=directory, delete=False) as temp:
                partial = Path(temp.name)
            try:
                with urlopen(url, timeout=90) as src, partial.open("wb") as out:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
                if not matches(partial, digest):
                    raise ValueError(f"download checksum mismatch: {model}/{name}")
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
            print(f"verified {model}/{name}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--directory", type=Path, help="defaults to RETRIEVAL_MODEL_DIR in the application configuration")
    parser.add_argument("--endpoint", default="https://huggingface.co")
    args = parser.parse_args()
    if args.directory is None:
        from app.core.config import Settings
        args.directory = Settings().retrieval_model_dir
    if not args.directory:
        parser.error("set --directory or RETRIEVAL_MODEL_DIR")
    fetch(args.directory, args.endpoint)
