"""Read the supplied, registered slide comparisons without serving the HTML or its metadata."""

import base64
import hashlib
import json
from functools import lru_cache
from threading import Lock

from app.config import BACKEND_DIR

SOURCE = BACKEND_DIR.parent / "docs" / "MeDIAuto-AI (1) (1).html"
SOURCE_SHA256 = "372d1735c66c28d384022cf61283cd89b62c3bb832879caf21f1ed4d608fddd1"
_lock = Lock()


@lru_cache(maxsize=1)
def _images():
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        return {}
    # The standalone export stores a single JSON literal on one line.
    prefix = b"const embeddedManifest = "
    start = data.index(prefix) + len(prefix)
    manifest = json.loads(data[start:data.index(b";\n", start)])
    return {
        (pair["id"], side): base64.b64decode(pair["web"][side].split(",", 1)[1], validate=True)
        for pair in manifest["pairs"]
        for side in ("before", "after")
    }


def comparison_image(pair_id: str, side: str) -> bytes | None:
    try:
        with _lock:
            return _images().get((pair_id, side))
    except OSError:
        return None
