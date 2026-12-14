# -*- coding: utf-8 -*-
"""
Unit tests for WeViewCam i18n infrastructure, dictionary completeness,
placeholder consistency, and bilingual Excel header mapping.
"""

import json
import os
import re
import string
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def _flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        fk = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten(v, fk))
        else:
            out[fk] = str(v)
    return out


def _placeholders(text: str):
    formatter = string.Formatter()
    return {fname for _, fname, _, _ in formatter.parse(text) if fname is not None}


class TestI18nDictionaries(unittest.TestCase):
    def setUp(self):
        locales_dir = os.path.join(BASE_DIR, "locales")
        with open(os.path.join(locales_dir, "zh_CN.json"), "r", encoding="utf-8") as fh:
            self.zh = _flatten(json.load(fh))
        with open(os.path.join(locales_dir, "en_US.json"), "r", encoding="utf-8") as fh:
            self.en = _flatten(json.load(fh))

    def test_keys_match_exactly(self):
        missing_in_en = sorted(set(self.zh) - set(self.en))
        missing_in_zh = sorted(set(self.en) - set(self.zh))
        self.assertEqual(missing_in_en, [], f"Keys missing in en_US.json: {missing_in_en}")
        self.assertEqual(missing_in_zh, [], f"Keys missing in zh_CN.json: {missing_in_zh}")

    def test_placeholders_match(self):
        mismatches = []
        for k in sorted(set(self.zh) & set(self.en)):
            p_zh = _placeholders(self.zh[k])
            p_en = _placeholders(self.en[k])
            if p_zh != p_en:
                mismatches.append((k, p_zh, p_en))
        self.assertEqual(mismatches, [], f"Placeholder mismatches: {mismatches}")

    def test_all_source_tr_keys_exist(self):
        tr_pat = re.compile(r"""\btr\(\s*['"]([a-zA-Z0-9_.]+)['"]""")
        missing = []
        for sub in ("core", "ui", "plugins"):
            root = os.path.join(BASE_DIR, sub)
            for dp, _, files in os.walk(root):
                for fn in files:
                    if not fn.endswith(".py"):
                        continue
                    fp = os.path.join(dp, fn)
                    with open(fp, "r", encoding="utf-8") as fh:
                        content = fh.read()
                    for m in tr_pat.finditer(content):
                        key = m.group(1)
                        if key not in self.zh or key not in self.en:
                            missing.append((os.path.relpath(fp, BASE_DIR), key))
        self.assertEqual(missing, [], f"Missing tr() keys in locales: {missing}")

    def test_runtime_live_switch_and_fallback(self):
        from core.i18n import get_i18n, set_language, get_language, tr, get_language_signal

        seen = []
        get_language_signal().connect(lambda lang: seen.append(lang))

        set_language("en_US", persist=False)
        self.assertEqual(get_language(), "en_US")
        self.assertEqual(tr("common.cancel"), "Cancel")
        self.assertEqual(tr("sysmon.streams", count=4), "4 Streams")

        set_language("zh_CN", persist=False)
        self.assertEqual(get_language(), "zh_CN")
        self.assertEqual(tr("common.cancel"), "取消")
        self.assertEqual(tr("sysmon.streams", count=4), "4 路解码")

        self.assertEqual(tr("nonexistent.key.xyz"), "nonexistent.key.xyz")
        self.assertIn("en_US", seen)
        self.assertIn("zh_CN", seen)

    def test_excel_bilingual_header_mapping(self):
        from core.device_excel_helper import DeviceExcelHelper

        en_headers = [
            "Device Name*", "Device IP*", "Port", "Protocol",
            "Username*", "Password*", "Channel No (Optional)",
            "Channel Name (Optional)", "Enabled", "RTSP Port (Optional)",
        ]
        m_en = DeviceExcelHelper._map_headers(en_headers)
        self.assertEqual(m_en.get("name"), 0)
        self.assertEqual(m_en.get("ip"), 1)
        self.assertEqual(m_en.get("channel_no"), 6)
        self.assertEqual(m_en.get("channel_name"), 7)
        self.assertEqual(m_en.get("enabled"), 8)

        zh_headers = [
            "设备名称*", "设备IP*", "管理端口", "协议类型",
            "登录账号*", "登录密码*", "通道号(选填)",
            "通道名称(选填)", "是否启用", "RTSP端口(选填)",
        ]
        m_zh = DeviceExcelHelper._map_headers(zh_headers)
        self.assertEqual(m_zh.get("name"), 0)
        self.assertEqual(m_zh.get("channel_name"), 7)

    def test_pyqt_main_window_live_retranslate(self):
        try:
            from PyQt5.QtWidgets import QApplication
        except ImportError:
            self.skipTest("PyQt5 not installed")
        import tempfile
        from unittest.mock import patch
        from core.device_manager import DeviceManager
        from core.i18n import set_language
        from ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_devices = os.path.join(tmpdir, "devices.json")
            orig_init = DeviceManager.__init__

            def _isolated_init(dm_self, config_path="config/devices.json", auto_load=True):
                return orig_init(dm_self, config_path=tmp_devices, auto_load=auto_load)

            app = QApplication.instance() or QApplication([])
            with patch.object(DeviceManager, "__init__", _isolated_init):
                set_language("zh_CN", persist=False)
                win = MainWindow()
                try:
                    win._ensure_playback_view()
                    self.assertIn("实时监控", win.btn_nav_live.text())
                    self.assertIn("录像回放", win.btn_nav_playback.text())

                    set_language("en_US", persist=False)
                    app.processEvents()
                    self.assertIn("Live View", win.btn_nav_live.text())
                    self.assertIn("Playback", win.btn_nav_playback.text())
                    self.assertEqual(win.live_view.btn_snap.text().strip(), "Snapshot")
                    self.assertEqual(win.playback_view.btn_play.text().strip(), "Play")
                    self.assertEqual(win.device_tree.title_label.text(), "Device Resources")

                    set_language("zh_CN", persist=False)
                    app.processEvents()
                    self.assertIn("实时监控", win.btn_nav_live.text())
                    self.assertEqual(win.device_tree.title_label.text(), "设备资源列表")
                finally:
                    win.close()


if __name__ == "__main__":
    unittest.main()
