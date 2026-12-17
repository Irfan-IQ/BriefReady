"""Download pinned, quantized ONNX assets into the optional local model root."""

import argparse
import hashlib
import urllib.request
from pathlib import Path


MODELS = (
    ("embedding", "sentence-transformers/all-MiniLM-L6-v2", "5641a7880f40ebf4035d05e60c5f9b7a9c272c84",
     "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
    ("nli", "cross-encoder/nli-MiniLM2-L6-H768", "c847a3c",
     "44391a5241a62e0083c1a8899a71e69a092b95aea5ba89e14062925468eceac7"),
)


def download(url: str, destination: Path, expected_sha256: str | None = None) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as output:
        while block := response.read(1024 * 1024):
            output.write(block)
            digest.update(block)
    if expected_sha256 and digest.hexdigest() != expected_sha256:
        temporary.unlink(missing_ok=True)
        raise ValueError(f"Checksum mismatch for {destination.name}")
    temporary.replace(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("models/semantic"))
    args = parser.parse_args()
    for folder, repository, revision, checksum in MODELS:
        root = args.root / folder
        for name, remote, expected in (("model.onnx", "onnx/model_quint8_avx2.onnx", checksum),
                                       ("tokenizer.json", "tokenizer.json", None),
                                       ("config.json", "config.json", None)):
            destination = root / name
            if destination.is_file():
                continue
            url = f"https://huggingface.co/{repository}/resolve/{revision}/{remote}"
            print(f"Downloading {repository}@{revision}/{remote}")
            download(url, destination, expected)
    print(f"Models ready under {args.root.resolve()}")


if __name__ == "__main__":
    main()
