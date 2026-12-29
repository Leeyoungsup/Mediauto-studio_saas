"""Approved tissue fields from the existing, non-NDP slide pyramid."""

import hashlib

from app import tile_generator
from app.path_utils import safe_subpath
from app.slide_identity import slide_cache_key

# Project -> slide cache suffix, level-zero tile, exact approved JPEG digest.
# Never substitute another field after a slide replacement or cache rebuild.
COVERS = {
    "pd-l1_br_mssfc5z7": ("8b75a7077c04", "37_63.jpeg",
        "73408e7d76fb0576d8b7c4c4443a7b0f2e999f61601deeda6517af9f6c023909"),
    "IHC(PD-L1)": ("14e53e4c2b62", "14_10.jpeg",
        "6839906378c6c2128eeaab4e1a8a106ea72ce8e62a56cc4c8a9d3019540d26dc"),
    "IHC(ER,PR)": ("277794dde9cf", "45_40.jpeg",
        "59dc2b17b850d98b47cfce5fcd729bd889c4e632294ffd00e39c379ffcc7bd41"),
    "IHC(HER2)": ("a32cc0b39ace", "123_25.jpeg",
        "e93af9996e1646caa14d53580365a296af28e18003ca20036948aaeca98eb5f3"),
    "IHC(KI-67)": ("b3f3ccd5b307", "47_35.jpeg",
        "515b04c64cb985c075c8bfe113c7afbff68541496b3f5aee09ca6e5ed25a2927"),
    "HnE(BR)": ("ad6cffb5461c", "41_49.jpeg",
        "d8580891456813390b7c2d9498176708d10cfdac3a78cc3cc70956fca099be1d"),
    "HnE(ST)": ("401df393a2a2", "7_11.jpeg",
        "fadbab9e87129b195f0e63ba5f42635703d77cc6f7a4a48799b9805c13445190"),
    "KP PD-L1(Breast)": ("7b5f224e35a4", "34_61.jpeg",
        "3ac51634cef97c97e40ce5924ca8cc86cdfbf6ae6ddff894dec664bf42ec773c"),
    "leica_pd-l1_st_mqkbqqym": ("23d28c8f9e1e", "159_41.jpeg",
        "9df8c963d9611b1f1e6b709c4485fed5e1b44f1480f7a456a9eb043e61dc758c"),
}


def product_cover(project: str) -> bytes | None:
    if project not in COVERS:
        return None
    suffix, tile, checksum = COVERS[project]
    root = safe_subpath(project)
    try:
        for source in root.rglob("*"):
            if not source.is_file() or not source.resolve().is_relative_to(root):
                continue
            path = str(source)
            if not slide_cache_key(path).endswith("__" + suffix):
                continue
            if not tile_generator.tiles_marker_matches_file(source.name, path):
                return None
            data = (tile_generator.get_tiles_dir_for_path(path) / "0" / tile).read_bytes()
            if hashlib.sha256(data).hexdigest() == checksum:
                return data
    except OSError:
        return None
    return None
