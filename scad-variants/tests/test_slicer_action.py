from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import slicer_action
from scadvariants import notify


class SlicerNotifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="scad-notify-"))
        patcher = mock.patch.object(notify, "_notify_dir", lambda: self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _queued(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.tmp.glob("*.json"))]

    def test_error_is_queued_for_the_tray(self) -> None:
        slicer_action.show_error("Слайсер не найден")
        (item,) = self._queued()
        self.assertEqual(item["title"], "Ошибка слайсера")
        self.assertEqual(item["body"], "Слайсер не найден")
        self.assertEqual(item["icon"], "error")

    def test_info_notice_uses_info_icon_and_is_truncated(self) -> None:
        slicer_action.notify("Слот", "x" * 900)
        (item,) = self._queued()
        self.assertEqual(item["icon"], "info")
        self.assertEqual(len(item["body"]), 500)


if __name__ == "__main__":
    unittest.main()
