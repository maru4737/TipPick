from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path


class AssetError(ValueError):
    pass


class AssetStore:
    def __init__(self, staging_root: Path, public_root: Path, max_bytes: int = 20 * 1024 * 1024, max_pixels: int = 40_000_000):
        self.staging_root = staging_root.resolve()
        self.public_root = public_root.resolve()
        self.max_bytes = max_bytes
        self.max_pixels = max_pixels
        self.records: dict[str, dict] = {}
        self.staging_root.mkdir(parents=True, exist_ok=True)

    def ingest_image(self, execution_id: str, staged_path: Path, provenance: dict) -> str:
        path = Path(staged_path)
        if path.is_symlink():
            raise AssetError("symlink asset is not accepted")
        try:
            path = path.resolve(strict=True)
            path.relative_to(self.staging_root)
        except (FileNotFoundError, ValueError) as exc:
            raise AssetError("asset path is outside staging root") from exc
        raw = path.read_bytes()
        if len(raw) > self.max_bytes:
            raise AssetError("asset is too large")
        width, height = self._png_dimensions(raw)
        if width * height > self.max_pixels:
            raise AssetError("image pixel count is too large")
        digest = hashlib.sha256(raw).hexdigest()
        artifact_id = f"asset_{digest[:24]}"
        private = self.staging_root / "accepted" / f"{artifact_id}.png"
        private.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, private)
        rights = provenance.get("rights")
        self.records[artifact_id] = {
            "id": artifact_id, "execution_id": execution_id, "private_path": str(private),
            "sha256": digest, "mime": "image/png", "byte_size": len(raw), "width": width,
            "height": height, "provenance": provenance, "status": "STAGED",
        }
        return artifact_id

    def prepare_public_image(self, artifact_id: str) -> str:
        record = self.records.get(artifact_id)
        if not record or record["status"] != "APPROVED" or record["provenance"].get("rights") not in {"owned", "cleared"}:
            raise AssetError("asset has no publication approval")
        source = Path(record["private_path"])
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise AssetError("asset bytes changed after review")
        target = self.public_root / f"{artifact_id}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        record["status"] = "PUBLIC"
        record["public_path"] = str(target)
        return artifact_id

    def approve(self, artifact_id: str, review: dict) -> None:
        record = self.records.get(artifact_id)
        if not record or review.get("sha256") != record["sha256"] or review.get("verdict") != "PASS":
            raise AssetError("review does not match asset")
        record["status"] = "APPROVED"

    @staticmethod
    def _png_dimensions(raw: bytes) -> tuple[int, int]:
        if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
            raise AssetError("only a real PNG asset is accepted")
        width = int.from_bytes(raw[16:20], "big")
        height = int.from_bytes(raw[20:24], "big")
        if not width or not height:
            raise AssetError("image dimensions are invalid")
        return width, height
