from pathlib import Path
import plistlib
import tempfile
import unittest

from patcher import inspect_backup, patch_backup, save_patch, verify_patch, verify_plist_data
from preview import apply_preview_values, find_version_hits, pretty_xml_from_data
from versions import lower_firmwares, parse_version, version_lt, Firmware


class VersionTests(unittest.TestCase):
    def test_parse_and_compare(self) -> None:
        self.assertEqual(parse_version("18.6.2"), (18, 6, 2))
        self.assertTrue(version_lt("17.7", "18.6.2"))
        self.assertFalse(version_lt("18.6.2", "18.6.2"))
        self.assertTrue(version_lt("18.6", "18.6.1"))

    def test_lower_filter(self) -> None:
        items = [
            Firmware("18.6.2", "22G100", "", False, "iPhone14,2"),
            Firmware("18.6.1", "22G90", "", False, "iPhone14,2"),
            Firmware("17.7", "21H16", "", False, "iPhone14,2"),
        ]
        lower = lower_firmwares(items, "18.6.2")
        self.assertEqual([item.version for item in lower], ["18.6.1", "17.7"])


class PatcherTests(unittest.TestCase):
    def test_patch_xml_and_binary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = {
                "Device Name": "测试机",
                "Product Type": "iPhone14,2",
                "Product Version": "18.6.2",
                "Build Version": "22G100",
            }
            manifest = {
                "IsEncrypted": False,
                "Lockdown": {
                    "ProductType": "iPhone14,2",
                    "ProductVersion": "18.6.2",
                    "BuildVersion": "22G100",
                },
            }
            (root / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_XML))
            (root / "Manifest.plist").write_bytes(plistlib.dumps(manifest, fmt=plistlib.FMT_BINARY))

            before = inspect_backup(root)
            self.assertEqual(before.product_version, "18.6.2")
            self.assertEqual(before.build_version, "22G100")
            self.assertEqual(before.product_type, "iPhone14,2")

            pending = verify_patch(root, "17.7", "21H16")
            self.assertTrue(pending.passed)
            self.assertTrue(any("已备份" in line for line in pending.logs))
            self.assertTrue(any("回读校验通过" in line for line in pending.logs))
            self.assertTrue(any("验证通过" in line for line in pending.logs))
            mid = inspect_backup(root)
            self.assertEqual(mid.product_version, "18.6.2")
            self.assertTrue(list(root.glob("*.tmp-verify")))

            logs = save_patch(pending)
            self.assertTrue(any("已保存 Info.plist" in line for line in logs))
            self.assertTrue(any("落盘校验通过" in line for line in logs))

            after = inspect_backup(root)
            self.assertEqual(after.product_version, "17.7")
            self.assertEqual(after.build_version, "21H16")

            info_data = plistlib.loads((root / "Info.plist").read_bytes())
            manifest_data = plistlib.loads((root / "Manifest.plist").read_bytes())
            self.assertEqual(info_data["Product Version"], "17.7")
            self.assertEqual(manifest_data["Lockdown"]["ProductVersion"], "17.7")
            bak = next(root.glob("Info.plist.bak-*"))
            bak_data = plistlib.loads(bak.read_bytes())
            self.assertEqual(bak_data["Product Version"], "18.6.2")
            self.assertTrue(list(root.glob("Manifest.plist.bak-*")))
            self.assertFalse(list(root.glob("*.tmp-verify")))

    def test_verify_rejects_wrong_version(self) -> None:
        issues = verify_plist_data(
            {"Product Version": "18.6.2", "Build Version": "22G100"},
            "17.7",
            "21H16",
            "Info.plist",
            require_lockdown=False,
        )
        self.assertTrue(issues)

    def test_failed_verify_keeps_original(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = {
                "Device Name": "测试机",
                "Product Type": "iPhone14,2",
                "Product Version": "18.6.2",
                "Build Version": "22G100",
            }
            (root / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_XML))
            (root / "Manifest.plist").write_bytes(
                plistlib.dumps({"Lockdown": {"ProductVersion": "18.6.2"}}, fmt=plistlib.FMT_BINARY)
            )
            original = (root / "Info.plist").read_bytes()

            def boom(*_args, **_kwargs):
                raise RuntimeError("模拟校验失败")

            import patcher

            old = patcher._roundtrip_and_verify
            patcher._roundtrip_and_verify = boom  # type: ignore[method-assign]
            try:
                with self.assertRaises(RuntimeError):
                    verify_patch(root, "17.7", "21H16")
            finally:
                patcher._roundtrip_and_verify = old  # type: ignore[method-assign]

            self.assertEqual((root / "Info.plist").read_bytes(), original)
            self.assertTrue(list(root.glob("Info.plist.bak-*")))


class PreviewTests(unittest.TestCase):
    def test_find_and_preview_locations(self) -> None:
        info = {
            "Device Name": "测试机",
            "Product Type": "iPhone14,2",
            "Product Version": "18.6.2",
            "Build Version": "22G100",
            "Applications": {"com.demo": {"CFBundleVersion": "9.9.9"}},
        }
        xml = pretty_xml_from_data(info)
        hits = find_version_hits(xml, "Info.plist")
        paths = {hit.path for hit in hits}
        self.assertIn("Product Version", paths)
        self.assertIn("Build Version", paths)
        self.assertTrue(all("Applications" not in hit.path for hit in hits))
        shown = apply_preview_values(xml, hits, "17.7", "21H16")
        self.assertIn("<string>17.7</string>", shown)
        self.assertIn("<string>21H16</string>", shown)
        self.assertIn("<string>9.9.9</string>", shown)

    def test_manifest_lockdown_path(self) -> None:
        xml = pretty_xml_from_data(
            {
                "Lockdown": {
                    "ProductType": "iPhone14,2",
                    "ProductVersion": "18.6.2",
                    "BuildVersion": "22G100",
                }
            }
        )
        hits = find_version_hits(xml, "Manifest.plist")
        paths = {hit.path: hit.value for hit in hits}
        self.assertEqual(paths.get("Lockdown.ProductVersion"), "18.6.2")
        self.assertEqual(paths.get("Lockdown.BuildVersion"), "22G100")


if __name__ == "__main__":
    unittest.main()
