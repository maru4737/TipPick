import struct
import tempfile
import unittest
from pathlib import Path

from src.content.assets import AssetError, AssetStore


def png(path: Path, width=10, height=10, signature=True):
    data = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0) + b"\x00\x00\x00\x00"
    path.write_bytes(data if signature else b"not-png")


class AssetIngestionTests(unittest.TestCase):
    def test_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "stage"
            root.mkdir()
            outside = Path(directory) / "outside.png"
            png(outside)
            with self.assertRaises(AssetError):
                AssetStore(root, Path(directory) / "public").ingest_image("e-1", outside, {"rights": "owned"})

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "stage"
            root.mkdir()
            target = root / "target.png"
            png(target)
            link = root / "link.png"
            link.symlink_to(target)
            with self.assertRaises(AssetError):
                AssetStore(root, Path(directory) / "public").ingest_image("e-1", link, {"rights": "owned"})

    def test_fake_png_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "stage"
            root.mkdir()
            fake = root / "fake.png"
            png(fake, signature=False)
            with self.assertRaises(AssetError):
                AssetStore(root, Path(directory) / "public").ingest_image("e-1", fake, {"rights": "owned"})

    def test_pixel_bomb_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "stage"
            root.mkdir()
            bomb = root / "bomb.png"
            png(bomb, width=100_000, height=100_000)
            with self.assertRaises(AssetError):
                AssetStore(root, Path(directory) / "public").ingest_image("e-1", bomb, {"rights": "owned"})

    def test_unapproved_asset_not_public(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "stage"
            root.mkdir()
            image = root / "good.png"
            png(image)
            store = AssetStore(root, Path(directory) / "public")
            artifact_id = store.ingest_image("e-1", image, {"rights": "unknown"})
            with self.assertRaises(AssetError):
                store.prepare_public_image(artifact_id)


if __name__ == "__main__":
    unittest.main()
