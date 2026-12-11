from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scadvariants import cleanup, family_page, library, notify, settings
from scadvariants.cleanup import Policy

DAY = 86400.0


def set_age(path: Path, days: float, now: float) -> None:
    stamp = now - days * DAY
    os.utime(path, (stamp, stamp))


class CleanupTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.root = base / "models"
        self.root.mkdir()
        self.state = base / "state"
        self.now = time.time()
        for patch in (
            mock.patch.object(settings, "SETTINGS_PATH", self.state / "ui-settings.json"),
            mock.patch.object(settings, "DEFAULT_ROOT", self.root),
            mock.patch.object(cleanup, "USAGE_PATH", self.state / "usage.json"),
            mock.patch.object(notify, "_notify_dir", lambda: self.state / "notifications"),
            mock.patch.object(library, "INDEX_PATH", self.state / "index.json"),
            mock.patch.object(library, "stl_preview", lambda path: None),
            mock.patch.dict(os.environ, {}, clear=False),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(settings.ENV_ROOTS, None)

    # -- fixtures -----------------------------------------------------------

    def model(
        self,
        name: str,
        *,
        days: float = 30,
        source: str = "cube(1);",
        render_days: float | None = None,
        rendered: bool = True,
    ) -> Path:
        """A source file ``days`` old and its render folder (8013 removable bytes)."""
        scad = self.root / f"{name}.scad"
        scad.write_text(source, encoding="utf-8")
        set_age(scad, days, self.now)
        if rendered:
            folder = self.root / f"{name}_renders"
            folder.mkdir()
            manifest = {
                "schema": 1,
                "source": {"abs": str(scad), "rel": scad.name},
                "source_sha256": cleanup.sha256_file(scad),
                "status": "ok",
                "variants": [{"id": "a", "dims_mm": [10.0, 20.0, 30.0], "volume_mm3": 6000.0}],
            }
            (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (folder / "contact.png").write_bytes(b"c" * 1000)
            (folder / "index.html").write_text("<html></html>", encoding="utf-8")
            (folder / "a.png").write_bytes(b"a" * 2000)
            (folder / f"{name}.stl").write_bytes(b"s" * 5000)
            age = days if render_days is None else render_days
            for entry in folder.iterdir():
                set_age(entry, age, self.now)
            set_age(folder, age, self.now)
        return scad

    def render_dir(self, name: str) -> Path:
        return self.root / f"{name}_renders"

    def names(self, plan: cleanup.Plan) -> list[str]:
        return [item.name for item in plan.items]

    def plan(self, **policy: object) -> cleanup.Plan:
        return cleanup.build_plan([self.root], Policy(**policy), self.now)  # type: ignore[arg-type]


class FormatTests(unittest.TestCase):
    def test_format_bytes(self) -> None:
        self.assertEqual(cleanup.format_bytes(0), "0 Б")
        self.assertEqual(cleanup.format_bytes(999), "999 Б")
        self.assertEqual(cleanup.format_bytes(1536), "1,5 КБ")
        self.assertEqual(cleanup.format_bytes(640 * 1024**2), "640 МБ")
        self.assertEqual(cleanup.format_bytes(int(1.2 * 1024**3)), "1,2 ГБ")
        self.assertEqual(cleanup.format_bytes(-5), "0 Б")


class PolicyTests(CleanupTestCase):
    def test_off_by_default(self) -> None:
        policy = cleanup.load_policy()
        self.assertEqual(policy, Policy())
        self.assertFalse(policy.active)
        self.assertEqual(policy.describe(), "очистка выключена")

    def test_values_are_sanitised(self) -> None:
        settings.update_settings(
            cleanup_keep_versions="5",
            cleanup_max_age_days=-3,
            cleanup_keep_stl="yes",
            cleanup_auto=True,
        )
        policy = cleanup.load_policy()
        self.assertEqual((policy.keep_versions, policy.max_age_days), (5, 0))
        self.assertFalse(policy.keep_stl)  # only a real JSON true counts
        self.assertTrue(policy.auto)
        settings.update_settings(cleanup_keep_versions=True, cleanup_max_age_days="many")
        policy = cleanup.load_policy()
        self.assertEqual((policy.keep_versions, policy.max_age_days), (0, 0))
        settings.update_settings(cleanup_keep_versions=10**9)
        self.assertEqual(cleanup.load_policy().keep_versions, cleanup.MAX_VERSIONS)

    def test_override_wins_over_settings(self) -> None:
        settings.update_settings(cleanup_keep_versions=5)
        self.assertEqual(cleanup.load_policy(keep_versions=2).keep_versions, 2)
        self.assertEqual(cleanup.load_policy(keep_versions=None).keep_versions, 5)

    def test_describe(self) -> None:
        text = Policy(keep_versions=3, max_age_days=30, keep_stl=True).describe()
        self.assertIn("последних версий: 3", text)
        self.assertIn("30 дней", text)
        self.assertIn("STL остаются", text)


class PlanTests(CleanupTestCase):
    def test_nothing_without_a_policy(self) -> None:
        for n in range(1, 4):
            self.model(f"holder_v{n}", days=40 - n)
        self.assertEqual(self.plan().items, [])

    def test_keep_versions_spares_the_newest(self) -> None:
        for n in range(1, 6):
            self.model(f"holder_v{n}", days=60 - n)
        plan = self.plan(keep_versions=2)
        self.assertEqual(self.names(plan), ["holder_v1", "holder_v2", "holder_v3"])
        self.assertTrue(all(item.reason == "versions" for item in plan.items))
        self.assertEqual(plan.size, 3 * 8013)

    def test_keep_one_keeps_only_the_latest(self) -> None:
        for n in range(1, 4):
            self.model(f"a_v{n}", days=40)
        self.assertEqual(self.names(self.plan(keep_versions=1)), ["a_v1", "a_v2"])

    def test_age_never_touches_the_newest_version(self) -> None:
        self.model("old_v1", days=400)
        self.model("old_v2", days=300)  # newest of its family, yet ancient
        self.model("single", days=900)  # a model with one file only
        plan = self.plan(max_age_days=90)
        self.assertEqual(self.names(plan), ["old_v1"])
        self.assertEqual(plan.items[0].reason, "age")

    def test_age_applies_only_to_old_enough_versions(self) -> None:
        self.model("m_v1", days=200)
        self.model("m_v2", days=50)
        self.model("m_v3", days=1)
        self.assertEqual(self.names(self.plan(max_age_days=90)), ["m_v1"])

    def test_recent_edits_and_renders_are_left_alone(self) -> None:
        self.model("m_v1", days=0.04)  # edited an hour ago
        self.model("m_v2", days=40, render_days=0.5)  # rendered half a day ago
        self.model("m_v3", days=40)
        self.model("m_v4", days=40)
        self.assertEqual(self.names(self.plan(keep_versions=1)), ["m_v3"])

    def test_plain_name_is_version_zero(self) -> None:
        self.model("m", days=40)
        self.model("m_v2", days=40)
        self.assertEqual(self.names(self.plan(keep_versions=1)), ["m"])

    def test_families_in_other_folders_are_separate(self) -> None:
        self.model("m_v1", days=40)
        other = self.root / "sub"
        other.mkdir()
        (other / "m_v2.scad").write_text("cube(1);", encoding="utf-8")
        self.assertEqual(self.plan(keep_versions=1).items, [])

    def test_foreign_folders_are_skipped(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        (self.render_dir("m_v1") / "manifest.json").write_text("{}", encoding="utf-8")
        set_age(self.render_dir("m_v1"), 40, self.now)
        self.assertEqual(self.plan(keep_versions=1).items, [])
        (self.render_dir("m_v1") / "manifest.json").unlink()
        self.assertEqual(self.plan(keep_versions=1).items, [])

    @unittest.skipUnless(hasattr(os, "symlink"), "needs symlinks")
    def test_symlinked_render_folder_is_skipped(self) -> None:
        self.model("m_v2", days=40)
        self.model("m_v1", days=40)
        real = self.root / "real-copy"
        self.render_dir("m_v1").rename(real)
        try:
            os.symlink(real, self.render_dir("m_v1"), target_is_directory=True)
        except OSError:
            self.skipTest("symlinks are not permitted here")
        self.assertEqual(self.plan(keep_versions=1).items, [])
        self.assertTrue((real / "contact.png").is_file())

    def test_already_cleaned_folders_are_not_listed_again(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        plan = self.plan(keep_versions=1)
        cleanup.apply_plan(plan, self.now)
        self.assertEqual(self.plan(keep_versions=1).items, [])

    def test_orphans(self) -> None:
        self.model("gone", days=40)
        (self.root / "gone.scad").unlink()
        self.model("fresh", days=2)
        (self.root / "fresh.scad").unlink()
        self.assertEqual(self.plan().items, [])  # off means off
        plan = self.plan(keep_versions=1)
        self.assertEqual(self.names(plan), ["gone"])  # "fresh" is younger than a week
        self.assertEqual(plan.items[0].reason, "orphan")
        self.assertIn("manifest.json", [p.name for p in plan.items[0].files])


class ApplyTests(CleanupTestCase):
    def two_versions(self) -> tuple[Path, Path]:
        return self.model("m_v1", days=40, source="cube(1);"), self.model("m_v2", days=10, source="cube(2);")

    def test_dry_run_changes_nothing(self) -> None:
        self.two_versions()
        self.plan(keep_versions=1)
        self.assertTrue((self.render_dir("m_v1") / "contact.png").is_file())
        self.assertFalse((self.render_dir("m_v1") / cleanup.MARKER).exists())

    def test_apply_removes_renders_and_keeps_the_rest(self) -> None:
        old, new = self.two_versions()
        notes = self.render_dir("m_v1") / "notes.txt"
        notes.write_text("keep me", encoding="utf-8")
        subdir = self.render_dir("m_v1") / "extra"
        subdir.mkdir()
        (subdir / "x.png").write_bytes(b"x")
        set_age(notes, 40, self.now)
        set_age(subdir, 40, self.now)
        set_age(self.render_dir("m_v1"), 40, self.now)

        result = cleanup.apply_plan(self.plan(keep_versions=1), self.now)

        folder = self.render_dir("m_v1")
        self.assertEqual((result.folders, result.files, result.freed, result.failed), (1, 4, 8013, 0))
        for name in ("contact.png", "index.html", "a.png", "m_v1.stl"):
            self.assertFalse((folder / name).exists(), name)
        for name in ("manifest.json", cleanup.MARKER, "notes.txt"):
            self.assertTrue((folder / name).is_file(), name)
        self.assertTrue((subdir / "x.png").is_file())
        self.assertTrue(old.is_file() and new.is_file())  # sources are sacred
        self.assertTrue((self.render_dir("m_v2") / "contact.png").is_file())

    def test_marker_follows_the_source_digest(self) -> None:
        old, _ = self.two_versions()
        folder = self.render_dir("m_v1")
        self.assertFalse(cleanup.is_cleaned(folder, old))
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        self.assertTrue(cleanup.is_cleaned(folder, old))
        self.assertRegex(cleanup.cleaned_on(folder), r"^\d\d\.\d\d\.\d{4}$")
        old.write_text("cube(99);", encoding="utf-8")  # the source really changed
        self.assertFalse(cleanup.is_cleaned(folder, old))
        cleanup.forget(folder)
        self.assertFalse((folder / cleanup.MARKER).exists())
        cleanup.forget(folder)  # a second call is harmless

    def test_touching_the_file_does_not_undo_a_cleanup(self) -> None:
        old, _ = self.two_versions()
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        set_age(old, 0, self.now)  # a sync client bumped the mtime, bytes are the same
        self.assertTrue(cleanup.is_cleaned(self.render_dir("m_v1"), old))

    def test_keep_stl(self) -> None:
        self.two_versions()
        result = cleanup.apply_plan(self.plan(keep_versions=1, keep_stl=True), self.now)
        self.assertEqual(result.freed, 3013)
        self.assertTrue((self.render_dir("m_v1") / "m_v1.stl").is_file())
        self.assertFalse((self.render_dir("m_v1") / "contact.png").exists())

    def test_contact_sheet_goes_first_and_failures_are_counted(self) -> None:
        self.two_versions()
        plan = self.plan(keep_versions=1)
        order: list[str] = []
        real_unlink = os.unlink

        def flaky(path: object, *args: object, **kwargs: object) -> None:
            name = Path(str(path)).name
            order.append(name)
            if name == "a.png":
                raise PermissionError("in use")
            real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

        with mock.patch.object(os, "unlink", flaky):
            result = cleanup.apply_plan(plan, self.now)
        self.assertEqual(order[0], "contact.png")
        self.assertEqual((result.files, result.failed), (3, 1))
        self.assertTrue((self.render_dir("m_v1") / "a.png").is_file())
        self.assertTrue(cleanup.is_cleaned(self.render_dir("m_v1"), self.root / "m_v1.scad"))

    def test_nothing_is_deleted_when_the_source_vanished_meanwhile(self) -> None:
        old, _ = self.two_versions()
        plan = self.plan(keep_versions=1)
        old.unlink()
        result = cleanup.apply_plan(plan, self.now)
        self.assertEqual(result.folders, 0)
        self.assertTrue((self.render_dir("m_v1") / "contact.png").is_file())

    def test_orphan_folder_is_removed_when_only_known_files_are_left(self) -> None:
        self.model("gone", days=40)
        (self.root / "gone.scad").unlink()
        self.model("kept", days=40)
        (self.root / "kept.scad").unlink()
        (self.render_dir("kept") / "notes.txt").write_text("mine", encoding="utf-8")
        set_age(self.render_dir("kept") / "notes.txt", 40, self.now)
        set_age(self.render_dir("kept"), 40, self.now)
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        self.assertFalse(self.render_dir("gone").exists())
        self.assertTrue((self.render_dir("kept") / "notes.txt").is_file())
        self.assertFalse((self.render_dir("kept") / "contact.png").exists())

    def test_a_file_swapped_for_a_directory_is_left_alone(self) -> None:
        self.two_versions()
        plan = self.plan(keep_versions=1)
        target = self.render_dir("m_v1") / "a.png"
        target.unlink()
        target.mkdir()
        (target / "inner.txt").write_text("x", encoding="utf-8")
        cleanup.apply_plan(plan, self.now)
        self.assertTrue((target / "inner.txt").is_file())


class LibraryIntegrationTests(CleanupTestCase):
    def statuses(self) -> dict[str, str]:
        data = library.scan(self.root)
        return {item["name"]: item["status"] for item in data["scad"]}

    def test_cleaned_versions_are_not_pending(self) -> None:
        old = self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        self.assertEqual(self.statuses(), {"m_v1.scad": "ready", "m_v2.scad": "ready"})
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        self.assertEqual(self.statuses(), {"m_v1.scad": "cleaned", "m_v2.scad": "ready"})
        old.write_text("cube(7);", encoding="utf-8")
        self.assertEqual(self.statuses()["m_v1.scad"], "pending")

    def test_scan_entry_of_a_cleaned_version_has_no_contact(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        entry = next(i for i in library.scan(self.root)["scad"] if i["name"] == "m_v1.scad")
        self.assertEqual(entry["contact"], "")
        self.assertEqual(entry["family"], next(i for i in library.scan(self.root)["scad"] if i["name"] == "m_v2.scad")["family"])


class UsageTests(CleanupTestCase):
    def test_usage_counts_every_render_folder(self) -> None:
        self.model("a", days=1)
        self.model("b_v1", days=1)
        (self.root / "not_a_render").mkdir()
        (self.root / "not_a_render" / "big.bin").write_bytes(b"x" * 99999)
        snapshot = cleanup.usage([self.root])
        manifests = sum((self.render_dir(n) / "manifest.json").stat().st_size for n in ("a", "b_v1"))
        self.assertEqual(snapshot["folders"], 2)
        self.assertEqual(snapshot["total_bytes"], 2 * 8013 + manifests)
        self.assertEqual(snapshot["roots"][0]["root"], str(self.root))

    def test_dir_bytes_ignores_links_and_missing_folders(self) -> None:
        self.model("a", days=1)
        self.assertEqual(cleanup.dir_bytes(self.root / "missing"), 0)
        self.assertGreater(cleanup.dir_bytes(self.render_dir("a")), 8013)

    def test_maintain_reports_but_does_not_delete_without_auto(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        snapshot = cleanup.maintain([self.root], policy=Policy(keep_versions=1), now=self.now)
        self.assertEqual(snapshot["reclaimable_bytes"], 8013)
        self.assertEqual(snapshot["reclaimable_folders"], 1)
        self.assertTrue((self.render_dir("m_v1") / "contact.png").is_file())
        written = json.loads(cleanup.USAGE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(written["policy"]["keep_versions"], 1)
        self.assertFalse((self.state / "notifications").exists())

    def test_maintain_applies_an_automatic_policy_and_announces_it(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        snapshot = cleanup.maintain([self.root], policy=Policy(keep_versions=1, auto=True), now=self.now)
        self.assertFalse((self.render_dir("m_v1") / "contact.png").exists())
        self.assertEqual(snapshot["reclaimable_bytes"], 0)
        balloons = list((self.state / "notifications").glob("*.json"))
        self.assertEqual(len(balloons), 1)
        self.assertIn("Освобождено", json.loads(balloons[0].read_text(encoding="utf-8"))["body"])

    def test_maintain_uses_the_saved_settings(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        settings.update_settings(cleanup_keep_versions=1, cleanup_auto=True)
        cleanup.maintain([self.root], now=self.now, announce=False)
        self.assertFalse((self.render_dir("m_v1") / "contact.png").exists())
        self.assertTrue((self.render_dir("m_v2") / "contact.png").is_file())


class CommandLineTests(CleanupTestCase):
    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cleanup.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_lists_and_deletes_nothing(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        code, out, _ = self.run_cli("--root", str(self.root), "--keep-versions", "1")
        self.assertEqual(code, 0)
        self.assertIn("m_v1", out)
        self.assertIn("пробный запуск", out)
        self.assertTrue((self.render_dir("m_v1") / "contact.png").is_file())

    def test_apply(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        code, out, _ = self.run_cli("--root", str(self.root), "--keep-versions", "1", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("Освобождено", out)
        self.assertFalse((self.render_dir("m_v1") / "contact.png").exists())
        self.assertFalse(cleanup.USAGE_PATH.exists())  # an explicit --root is a one-off

    def test_apply_needs_a_policy(self) -> None:
        code, _, err = self.run_cli("--root", str(self.root), "--apply")
        self.assertEqual(code, 2)
        self.assertIn("--keep-versions", err)

    def test_json_and_usage_output(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        code, out, _ = self.run_cli("--root", str(self.root), "--keep-versions", "1", "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["reclaimable_bytes"], 8013)
        self.assertEqual([item["name"] for item in payload["items"]], ["m_v1"])
        code, out, _ = self.run_cli("--root", str(self.root), "--usage")
        self.assertEqual(code, 0)
        self.assertIn("Всего:", out)

    def test_save_persists_the_policy_and_refreshes_usage(self) -> None:
        self.model("m_v1", days=40)
        self.model("m_v2", days=40)
        code, _, _ = self.run_cli("--keep-versions", "3", "--keep-stl", "--auto", "--save")
        self.assertEqual(code, 0)
        data = settings.read_settings()
        self.assertEqual(
            (data["cleanup_keep_versions"], data["cleanup_keep_stl"], data["cleanup_auto"]),
            (3, True, True),
        )
        self.assertNotIn("cleanup_max_age_days", data)
        self.assertTrue(cleanup.USAGE_PATH.is_file())  # default roots: the tray numbers are refreshed


class FamilyPageTests(CleanupTestCase):
    def test_page_marks_cleaned_versions_and_shows_disk_use(self) -> None:
        self.model("holder_v1", days=40)
        self.model("holder_v2", days=40)
        cleanup.apply_plan(self.plan(keep_versions=1), self.now)
        page = family_page.render_page(self.root, "holder", lambda path: "tok")
        assert page is not None
        self.assertIn("превью удалены", page)
        self.assertIn("на диске", page)
        self.assertIn("рендеры занимают", page)
        data = json.loads(page.split('id="family-data">')[1].split("</script>")[0].replace("\\u003c", "<"))
        statuses = {m["name"]: m["status"] for m in data["members"]}
        self.assertEqual(statuses, {"holder_v2.scad": "ok", "holder_v1.scad": "cleaned"})
        # the kept manifest still gives the old version's size for the comparison
        self.assertEqual(next(m for m in data["members"] if m["name"] == "holder_v1.scad")["dims"], [10.0, 20.0, 30.0])


if __name__ == "__main__":
    unittest.main()
