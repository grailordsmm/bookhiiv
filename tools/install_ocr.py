"""Install the pinned English Tesseract fast data locally."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

DEST = Path(__file__).resolve().parents[1] / ".tools" / "tessdata" / "eng.traineddata"
URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata"
DIGEST = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"


def install():
    data = DEST.read_bytes() if DEST.exists() else urlopen(URL, timeout=60).read()
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected English OCR model checksum")
    DEST.parent.mkdir(exist_ok=True, parents=True)
    if not DEST.exists():
        DEST.write_bytes(data)


if __name__ == "__main__":
    install()
