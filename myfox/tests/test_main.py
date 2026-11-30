from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from myfox import __main__ as cli
from myfox import completion, i18n, importer, paths, reinstall, uninstall
from myfox.install_form import Cancelled
from myfox.state import State, state_file
from ._helpers import IsolatedStateCase, firefox_store, WINDOWS, only_linux


def _run(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli.main(argv)
    return rc, buf.getvalue()


class UninstallTests(IsolatedStateCase):
    def setUp(self):
        super().setUp()
        running = mock.patch("myfox.firefox.running_pids", return_value=[])
        running.start()
        self.addCleanup(running.stop)

    def _installed(self, d: str, **extra) -> tuple[State, Path]:
        install_dir = Path(d) / "firefox"
        install_dir.mkdir()
        state = State()
        state.set("install_dir", str(install_dir))
        for key, value in extra.items():
            state.set(key, value)
        state.save()
        return state, install_dir

    def test_not_installed_is_a_noop(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.cmd_uninstall(State(), noninteractive=True), 0)
        self.assertEqual(err.getvalue().strip(), i18n.t("err_not_installed"))

    def test_noninteractive_removes_the_install_dir_and_clears_state(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, install_dir = self._installed(d)
            rc = cli.cmd_uninstall(state, noninteractive=True)
            self.assertEqual(rc, 0)
            self.assertFalse(install_dir.exists())
            self.assertFalse(state_file().exists())
            self.assertFalse(state_file().parent.exists())

    def test_takes_its_completion_scripts_along(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            zsh = Path(d) / "zfunc" / "_myfox"
            zsh.parent.mkdir()
            zsh.write_text(completion.SCRIPTS["zsh"], encoding="utf-8")
            foreign = Path(d) / "zfunc" / "_other"
            foreign.write_text("#compdef other\n", encoding="utf-8")
            state, _install_dir = self._installed(d, completions=[str(zsh), str(foreign)])
            cli.cmd_uninstall(state, noninteractive=True)
            self.assertEqual((zsh.exists(), foreign.exists()), (False, True))

    def test_without_a_terminal_and_yes_removes_nothing(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()) as err, \
             mock.patch("myfox.ui._has_tty", return_value=False):
            state, install_dir = self._installed(d)
            rc = cli.cmd_uninstall(state, noninteractive=False)
            self.assertEqual(rc, 1)
            self.assertTrue(install_dir.exists())
            self.assertEqual(State().get("install_dir"), str(install_dir))
        self.assertIn("myfox uninstall -y", err.getvalue())

    def test_running_firefox_blocks_it(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()) as err, \
             mock.patch("myfox.firefox.running_pids", return_value=[42]):
            state, install_dir = self._installed(d)
            self.assertEqual(cli.cmd_uninstall(state, noninteractive=True), 1)
            self.assertTrue(install_dir.exists())
        self.assertIn(i18n.t("err_firefox_running"), err.getvalue())

    def test_unregisters_the_profile_without_touching_its_files(self):
        # Only the browser install is removed – the profile (bookmarks,
        # history) stays so a later reinstall can find it again.
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            profile_dir = Path(d) / "profile"
            profile_dir.mkdir()
            (profile_dir / "places.sqlite").write_text("", encoding="utf-8")
            state, _install_dir = self._installed(d, profile_dir=str(profile_dir), install_hash="DEADBEEF")

            with mock.patch("myfox.profiles.remove_myfox_section") as remove_section, \
                 mock.patch("myfox.profiles.unpin_install") as unpin:
                cli.cmd_uninstall(state, noninteractive=True)

            remove_section.assert_called_once_with(profile_dir)
            unpin.assert_called_once_with("DEADBEEF")
            self.assertTrue((profile_dir / "places.sqlite").exists())

    def _with_profile(self, d: str, created: bool) -> tuple[State, Path]:
        profile_dir = Path(d) / "profile"
        profile_dir.mkdir()
        if created:
            (profile_dir / ".myfox-created").write_text("", encoding="utf-8")
        state, _install_dir = self._installed(d, profile_dir=str(profile_dir))
        return state, profile_dir

    def test_remove_profile_deletes_our_profile(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, profile_dir = self._with_profile(d, created=True)
            cli.cmd_uninstall(state, noninteractive=True, remove_profile=True)
            self.assertFalse(profile_dir.exists())

    def test_remove_profile_spares_a_profile_myfox_did_not_create(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, profile_dir = self._with_profile(d, created=False)
            cli.cmd_uninstall(state, noninteractive=True, remove_profile=True)
            self.assertTrue(profile_dir.exists())

    def test_every_myfox_profile_and_only_created_ones_go(self):
        store = firefox_store()
        used, made, applied = store / "myfox-1", store / "myfox-2", store / "aaaa.work"
        for p in (used, made, applied):
            p.mkdir(parents=True)
            (p / "prefs.js").touch()
            (p / ".myfox").touch()
        (used / ".myfox-created").touch()
        (made / ".myfox-created").touch()
        (store / "profiles.ini").write_text(
            "".join(f"[Profile{i}]\nName=n{i}\nIsRelative=1\nPath={p.name}\n\n"
                    for i, p in enumerate((used, made, applied))), encoding="utf-8")
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d, profile_dir=str(used))
            task = uninstall.build(state)
            self.assertEqual([v for _k, v in task.rows[2:]], [paths.shown(p) for p in (used, made, applied)])
            self.assertEqual(task.options[0].label, i18n.t("uninstall_remove_profiles"))
            cli.cmd_uninstall(state, noninteractive=True, remove_profile=True)
        self.assertEqual((used.exists(), made.exists(), applied.exists()), (False, False, True))
        self.assertEqual((store / "profiles.ini").read_text(encoding="utf-8").count("[Profile"), 1)

    def test_without_yes_both_commands_are_named(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()) as err, \
             mock.patch("myfox.ui._has_tty", return_value=False):
            state, profile_dir = self._with_profile(d, created=True)
            self.assertEqual(cli.cmd_uninstall(state, noninteractive=False), 1)
            self.assertTrue(profile_dir.exists())
        self.assertEqual(err.getvalue().splitlines(), [
            i18n.t("needs_yes_uninstall", "myfox uninstall -y"),
            i18n.t("needs_yes_uninstall_profile", "myfox uninstall -y --remove-profile"),
        ])



def task_plain_run(t) -> bool:
    from myfox.ui import task_plain

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return task_plain.run(t, confirmed=True)


class RemoveTreeTests(unittest.TestCase):
    def test_removes_everything_and_reports_how_far_it_got(self):
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp) / "firefox"
            for i in range(120):
                (top / f"d{i % 3}").mkdir(parents=True, exist_ok=True)
                (top / f"d{i % 3}" / f"f{i}").write_text("x")
            fractions = []
            uninstall._remove_tree(top, fractions.append)
            self.assertFalse(top.exists())
        self.assertEqual(fractions, sorted(fractions))
        self.assertGreater(len(fractions), 2)
        self.assertEqual(fractions[-1], 1.0)


class UninstallRestoreSyncTests(IsolatedStateCase):
    """An import that moved the account: uninstall moves it back."""

    ACCOUNT = '{"accountData": {"email": "a@b"}}'
    PREFS = 'user_pref("browser.x", 1);\nuser_pref("services.sync.username", "a@b");\n'

    def setUp(self):
        super().setUp()
        running = mock.patch("myfox.firefox.running_pids", return_value=[])
        running.start()
        self.addCleanup(running.stop)
        self.source = firefox_store() / "aaaa.work"
        self.source.mkdir(parents=True)
        (self.source / "signedInUser.json").write_text(self.ACCOUNT, encoding="utf-8")
        (self.source / "prefs.js").write_text(self.PREFS, encoding="utf-8")
        self.copy = self.source.parent / "myfox-1"
        self.copy.mkdir()
        (self.copy / ".myfox-created").touch()
        (self.copy / "signedInUser.json").write_text(self.ACCOUNT, encoding="utf-8")
        (self.copy / "prefs.js").write_text(self.PREFS, encoding="utf-8")
        importer.write_origin(self.copy, self.source, importer.SYNC_MOVE, importer.move_sync_out(self.source))
        install_dir = self.tmp_path / "firefox"
        install_dir.mkdir()
        self.state = State()
        for key, value in (("install_dir", str(install_dir)), ("profile_dir", str(self.copy))):
            self.state.set(key, value)
        self.state.save()

    def _uninstall(self, **kwargs) -> int:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as self.err:
            return cli.cmd_uninstall(self.state, noninteractive=True, **kwargs)

    def test_moves_the_account_back_and_signs_the_kept_copy_out(self):
        self.assertEqual(self._uninstall(), 0)
        self.assertEqual((self.source / "signedInUser.json").read_text(encoding="utf-8"), self.ACCOUNT)
        self.assertIn("services.sync.username", (self.source / "prefs.js").read_text(encoding="utf-8"))
        self.assertFalse(list(self.source.glob("*" + importer.BACKUP_SUFFIX)))
        self.assertFalse((self.copy / "signedInUser.json").exists())
        self.assertNotIn("services.sync.", (self.copy / "prefs.js").read_text(encoding="utf-8"))

    def test_with_the_copy_removed(self):
        self.assertEqual(self._uninstall(remove_profile=True), 0)
        self.assertTrue((self.source / "signedInUser.json").is_file())
        self.assertFalse(self.copy.exists())

    def test_no_restore_sync_leaves_both_as_they_are(self):
        self.assertEqual(self._uninstall(restore_sync=False), 0)
        self.assertFalse((self.source / "signedInUser.json").exists())
        self.assertTrue(list(self.source.glob("*" + importer.BACKUP_SUFFIX)))
        self.assertTrue((self.copy / "signedInUser.json").is_file())

    def test_an_open_source_blocks_it_unless_left_alone(self):
        with mock.patch("myfox.sources.in_use", return_value=True):
            self.assertEqual(self._uninstall(), 1)
            self.assertIn(i18n.t("err_restore_sync_in_use", paths.shown(self.source)), self.err.getvalue())
            self.assertTrue(self.state.get("install_dir"))
            self.assertEqual(self._uninstall(restore_sync=False), 0)

    def test_the_option_follows_the_checkbox(self):
        task = uninstall.build(self.state)
        restore = task.options[-1]
        self.assertEqual(restore.label, i18n.t("uninstall_restore_sync", paths.shown(self.source)))
        with mock.patch("myfox.sources.in_use", return_value=True):
            self.assertTrue(task.rechecked())
            restore.value = False
            self.assertTrue(task.rechecked())
            self.assertIsNone(task.blocked)

    def test_one_option_per_import_that_moved_an_account(self):
        second = self.source.parent / "bbbb.home"
        second.mkdir()
        (second / "signedInUser.json").write_text(self.ACCOUNT, encoding="utf-8")
        (second / "prefs.js").write_text(self.PREFS, encoding="utf-8")
        copy2 = self.source.parent / "myfox-2"
        copy2.mkdir()
        for f in (".myfox", ".myfox-created", "prefs.js"):
            (copy2 / f).touch()
        (self.copy / ".myfox").touch()
        (self.copy / "prefs.js").touch()
        importer.write_origin(copy2, second, importer.SYNC_MOVE, importer.move_sync_out(second))
        task = uninstall.build(self.state)
        self.assertEqual([o.label for o in task.options[1:]],
                         [i18n.t("uninstall_restore_sync", paths.shown(p)) for p in (self.source, second)])
        task.options[2].value = False
        self.assertTrue(task_plain_run(task))
        self.assertTrue((self.source / "signedInUser.json").is_file())
        self.assertFalse((second / "signedInUser.json").exists())

    def test_no_option_once_the_source_signed_in_again(self):
        (self.source / "signedInUser.json").write_text("{}", encoding="utf-8")
        task = uninstall.build(self.state)
        self.assertEqual(len(task.options), 1)
        self._uninstall()
        self.assertEqual((self.source / "signedInUser.json").read_text(encoding="utf-8"), "{}")

    def test_without_yes_the_keep_command_is_named(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err, \
             mock.patch("myfox.ui._has_tty", return_value=False):
            self.assertEqual(cli.cmd_uninstall(self.state, noninteractive=False), 1)
        self.assertIn(i18n.t("needs_yes_uninstall_keep_sync", "myfox uninstall -y --no-restore-sync"),
                      err.getvalue().splitlines())


def _fake_tarball(dest, lang, channel, on_download=None, on_extract=None, on_wait=None):
    (Path(dest) / "firefox").write_text("new", encoding="utf-8")
    return "158.0"


class ReinstallTests(IsolatedStateCase):
    def setUp(self):
        super().setUp()
        for target, value in (("myfox.firefox.running_pids", []), ("myfox.desktop.write_entry", None)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("myfox.tweaks.install", return_value="158.2")
        self.tweaks_install = patcher.start()
        self.addCleanup(patcher.stop)

    def _installed(self, d: str, **extra) -> tuple[State, Path]:
        install_dir = Path(d) / "firefox"
        install_dir.mkdir()
        (install_dir / "firefox").write_text("old", encoding="utf-8")
        state = State()
        state.set("install_dir", str(install_dir))
        for key, value in extra.items():
            state.set(key, value)
        state.save()
        return state, install_dir

    def test_not_installed_returns_an_error(self):
        self.assertEqual(cli.cmd_reinstall(State()), 1)

    def test_shows_a_beta_version_whole(self):
        with tempfile.TemporaryDirectory() as d:
            state, _install_dir = self._installed(d, firefox_version="158.0b4", channel="beta")
            rows = dict(reinstall.build(state).rows)
        self.assertEqual(rows[i18n.t("row_firefox")], "158.0b4")

    def test_swaps_in_the_new_firefox_and_reapplies_tweaks(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            profile_dir = Path(d) / "profile"
            profile_dir.mkdir()
            state, install_dir = self._installed(d, profile_dir=str(profile_dir), lang="ru", channel="beta")

            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball) as install, \
                 mock.patch("myfox.profiles.pin_install", return_value="HASH") as pin, \
                 mock.patch("myfox.apply.reapply_tweaks") as reapply:
                rc = cli.cmd_reinstall(state, noninteractive=True)

            self.assertEqual(rc, 0)
            self.assertEqual(install.call_args.args[1:], ("ru", "beta"))
            self.assertEqual((install_dir / "firefox").read_text(encoding="utf-8"), "new")
            self.assertTrue((install_dir / ".myfox-installed").is_file())
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["firefox", "profile"])  # no leftovers
            pin.assert_called_once()
            self.assertEqual(reapply.call_args.args[:2], (install_dir, [profile_dir]))
            self.assertEqual(State().get("install_hash"), "HASH")
            self.assertEqual(State().get("firefox_version"), "158.0")

    def test_switches_stable_to_beta_on_request(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d, channel="stable")
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball) as install:
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True, beta=True), 0)
            self.assertEqual(install.call_args.args[2], "beta")
            self.assertEqual(State().get("channel"), "beta")

    def test_stable_stays_stable_without_the_switch(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d, channel="stable")
            self.assertEqual(len(reinstall.build(state).options), 1)
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball) as install:
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True), 0)
            self.assertEqual(install.call_args.args[2], "stable")
            self.assertEqual(State().get("channel"), "stable")

    def test_beta_offers_no_way_back_to_stable(self):
        with tempfile.TemporaryDirectory() as d:
            state, _install_dir = self._installed(d, channel="beta")
            self.assertEqual(reinstall.build(state, beta=True).options, [])

    def test_a_running_firefox_blocks_unless_it_may_be_restarted(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("myfox.firefox.running_pids", return_value=[42]):
            state, _install_dir = self._installed(d, channel="beta", tweaks_version="161.2")
            task = reinstall.build(state)
            self.assertEqual(task.blocked, i18n.t("err_firefox_running_restart"))
            task.options[0].value = True
            task.rechecked()
            self.assertIsNone(task.blocked)
            self.assertIsNone(reinstall.build(state, restart=True).blocked)
            # Tweaks too old to close Firefox: only closing it by hand.
            state.set("tweaks_version", "160.1")
            self.assertEqual(reinstall.build(state).options, [])
            self.assertEqual(reinstall.build(state, restart=True).blocked, i18n.t("err_firefox_running"))

    def test_restart_closes_firefox_after_the_download_and_starts_it_again(self):
        events = []

        def fake_tarball(dest, lang, channel, **_kwargs):
            events.append("download")
            return _fake_tarball(dest, lang, channel)

        def fake_quit(install_dir, open_dirs, on_wait=None):
            events.append("quit")
            return True

        def fake_reapply(*_args):
            events.append("reapply")

        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            profile_dir = Path(d) / "profile"
            profile_dir.mkdir()
            state, install_dir = self._installed(d, profile_dir=str(profile_dir), tweaks_version="161.2")
            with mock.patch("myfox.firefox.install_tarball", side_effect=fake_tarball), \
                 mock.patch("myfox.sources.listing", return_value=[]), \
                 mock.patch("myfox.firefox.quit_and_wait", side_effect=fake_quit), \
                 mock.patch("myfox.firefox.start", side_effect=lambda *a: events.append("start")), \
                 mock.patch("myfox.profiles.pin_install", return_value="HASH"), \
                 mock.patch("myfox.apply.reapply_tweaks", side_effect=fake_reapply):
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True, restart=True), 0)
            self.assertEqual(events, ["download", "quit", "reapply", "start"])
            self.assertEqual((install_dir / "firefox").read_text(encoding="utf-8"), "new")

    def test_restart_starts_firefox_again_after_a_failure(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            state, _install_dir = self._installed(d, tweaks_version="161.2")
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball), \
                 mock.patch("myfox.sources.listing", return_value=[]), \
                 mock.patch("myfox.firefox.quit_and_wait", return_value=True), \
                 mock.patch("myfox.desktop.write_entry", side_effect=OSError("disk full")), \
                 mock.patch("myfox.firefox.start") as start:
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True, restart=True), 1)
            start.assert_called_once()

    def test_failed_download_keeps_the_current_firefox(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            state, install_dir = self._installed(d)
            with mock.patch("myfox.firefox.install_tarball", side_effect=OSError("offline")):
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True), 1)
            self.assertEqual((install_dir / "firefox").read_text(encoding="utf-8"), "old")
            self.assertEqual([p.name for p in Path(d).iterdir()], ["firefox"])

    def test_stopped_during_the_download_keeps_the_current_firefox(self):
        def fake(dest, lang, channel, on_download=None, **_kwargs):
            on_download(1, 2)
            return _fake_tarball(dest, lang, channel)

        def progress(message, fraction):
            if message != i18n.t("progress_tweaks_download"):
                raise Cancelled()

        with tempfile.TemporaryDirectory() as d:
            state, install_dir = self._installed(d)
            with mock.patch("myfox.firefox.install_tarball", side_effect=fake), self.assertRaises(Cancelled):
                reinstall.run(state, progress)
            self.assertEqual((install_dir / "firefox").read_text(encoding="utf-8"), "old")
            self.assertEqual([p.name for p in Path(d).iterdir()], ["firefox"])

    def test_a_stop_after_the_swap_is_too_late(self):
        def progress(message, fraction):
            if message != i18n.t("progress_tweaks_download"):
                raise Cancelled()

        with tempfile.TemporaryDirectory() as d:
            profile_dir = Path(d) / "profile"
            profile_dir.mkdir()
            state, install_dir = self._installed(d, profile_dir=str(profile_dir))
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball), \
                 mock.patch("myfox.profiles.pin_install", return_value="HASH"), \
                 mock.patch("myfox.apply.reapply_tweaks") as reapply:
                reinstall.run(state, progress)
            self.assertEqual((install_dir / "firefox").read_text(encoding="utf-8"), "new")
            reapply.assert_called_once()
            self.assertEqual(State().get("firefox_version"), "158.0")

    def test_downloads_the_installed_tweaks_release_again(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d, tweaks_version="158.1")
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball), \
                 mock.patch.dict(os.environ, {"MYFOX_TWEAKS_LOCAL": ""}):
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True), 0)
            self.assertEqual(self.tweaks_install.call_args.args[0].tag, "158.1")
            self.assertEqual(State().get("tweaks_version"), "158.2")

    def test_without_tweaks_downloads_none(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d, tweaks=False)
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball):
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True), 0)
            self.tweaks_install.assert_not_called()

    def test_skips_profile_steps_when_no_profile_is_recorded(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            state, _install_dir = self._installed(d)
            with mock.patch("myfox.firefox.install_tarball", side_effect=_fake_tarball), \
                 mock.patch("myfox.profiles.pin_install") as pin, \
                 mock.patch("myfox.apply.reapply_tweaks") as reapply:
                self.assertEqual(cli.cmd_reinstall(state, noninteractive=True), 0)
            pin.assert_not_called()
            reapply.assert_not_called()


class RefreshTests(IsolatedStateCase):
    def test_not_installed_returns_an_error(self):
        self.assertEqual(cli.cmd_refresh(State(), force=False, gui=False, noninteractive=False), 1)

    def test_installed_hands_over_to_refresh_run(self):
        state = State()
        state.set("install_dir", "/opt/firefox")
        with mock.patch("myfox.refresh.run", return_value=0) as run:
            self.assertEqual(cli.cmd_refresh(state, force=True, gui=True, noninteractive=False), 0)
        run.assert_called_once_with(state, gui=True, noninteractive=False, force=True)


class DispatchWiringTests(IsolatedStateCase):
    """argv -> cmd_* wiring in main() – the commands' own logic is tested
    directly above, this only checks main() calls the right one with the
    right arguments."""

    def test_refresh_flags_are_forwarded(self):
        with mock.patch("myfox.__main__.cmd_refresh", return_value=0) as cmd:
            cli.main(["refresh", "--force", "--gui", "-y"])
        cmd.assert_called_once_with(mock.ANY, force=True, gui=True, noninteractive=True)

    def test_uninstall_forwards_remove_profile(self):
        with mock.patch("myfox.__main__.cmd_uninstall", return_value=0) as cmd:
            cli.main(["uninstall", "--remove-profile", "-y"])
        cmd.assert_called_once_with(mock.ANY, True, gui=False, remove_profile=True, restore_sync=True)

    def test_reinstall_dispatches(self):
        with mock.patch("myfox.__main__.cmd_reinstall", return_value=0) as cmd:
            cli.main(["reinstall"])
        cmd.assert_called_once()

    def test_uninstall_forwards_the_noninteractive_flag(self):
        with mock.patch("myfox.__main__.cmd_uninstall", return_value=0) as cmd:
            cli.main(["uninstall", "-y"])
        cmd.assert_called_once_with(mock.ANY, True, gui=False, remove_profile=False, restore_sync=True)

    def test_uninstall_forwards_no_restore_sync(self):
        with mock.patch("myfox.__main__.cmd_uninstall", return_value=0) as cmd:
            cli.main(["uninstall", "-y", "--no-restore-sync"])
        cmd.assert_called_once_with(mock.ANY, True, gui=False, remove_profile=False, restore_sync=False)


class BrowserCommandTests(IsolatedStateCase):
    def test_not_installed_reports_and_exits_nonzero(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            rc, _out = _run(["browser"])
        self.assertEqual(rc, 1)
        self.assertEqual(err.getvalue().strip(), i18n.t("err_not_installed"))

    @unittest.skipUnless(WINDOWS, "Windows only")
    def test_runs_firefox_exe_on_windows(self):
        state = State()
        state.set("install_dir", r"C:\ff")
        state.save()
        with mock.patch("subprocess.call", return_value=0) as call:
            self.assertEqual(cli.main(["browser", "--new-window"]), 0)
        call.assert_called_once_with([str(Path(r"C:\ff") / "firefox.exe"), "--new-window"])

    @only_linux
    def test_execs_the_myfox_wrapper_when_present(self):
        state = State()
        state.set("install_dir", "/opt/firefox")
        state.save()

        with mock.patch("os.access", return_value=True) as access, \
             mock.patch("os.execv") as execv:
            cli.main(["browser", "--new-window"])

        access.assert_called_once_with("/opt/firefox/firefox-myfox", mock.ANY)
        execv.assert_called_once_with(
            "/opt/firefox/firefox-myfox",
            ["/opt/firefox/firefox-myfox", "--new-window"],
        )

    @only_linux
    def test_falls_back_to_plain_firefox_binary_when_no_wrapper(self):
        state = State()
        state.set("install_dir", "/opt/firefox")
        state.save()

        with mock.patch("os.access", return_value=False), \
             mock.patch("os.execv") as execv:
            cli.main(["browser"])

        execv.assert_called_once_with("/opt/firefox/firefox", ["/opt/firefox/firefox"])

    @only_linux
    def test_a_leading_dash_argument_reaches_firefox_untouched(self):
        # Regression: argparse.REMAINDER silently drops a leading "-"-style
        # token (a documented CPython limitation, confirmed independent of
        # this parser) – "browser" bypasses argparse entirely to dodge it,
        # see main(). --new-window is exactly the shape that broke.
        state = State()
        state.set("install_dir", "/opt/firefox")
        state.save()

        with mock.patch("os.access", return_value=True), \
             mock.patch("os.execv") as execv:
            cli.main(["browser", "--new-window"])

        execv.assert_called_once_with(
            "/opt/firefox/firefox-myfox",
            ["/opt/firefox/firefox-myfox", "--new-window"],
        )


class ParserStructureTests(IsolatedStateCase):
    def test_no_command_prints_help_and_exits_zero(self):
        rc, out = _run([])
        self.assertEqual(rc, 0)
        self.assertIn("myfox", out)

    def test_no_command_help_and_dash_h_help_agree_on_listing_browser(self):
        # "browser" isn't a real argparse subparser (see build_parser) –
        # both entry points into the top-level help must still mention it,
        # not just the bare-`myfox` one.
        _, bare = _run([])
        _, dash_h = _run(["--help"])
        self.assertIn("browser", bare)
        self.assertIn("browser", dash_h)

    def test_unknown_command_is_a_parser_error(self):
        with self.assertRaises(SystemExit) as ctx:
            cli.main(["nonsense"])
        self.assertEqual(ctx.exception.code, 2)

    def test_force_flag_only_exists_on_refresh(self):
        with self.assertRaises(SystemExit):
            cli.main(["uninstall", "--force"])


class VersionFlagTests(unittest.TestCase):
    def test_prints_the_package_version(self):
        import myfox

        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as exit_:
            cli.main(["--version"])
        self.assertEqual((exit_.exception.code, out.getvalue().strip()), (0, f"MyFox {myfox.__version__}"))


class SyncCliTests(IsolatedStateCase):
    def test_sync_rewrites_the_rendered_files(self):
        with mock.patch("myfox.refresh.sync_shortcut") as sync:
            self.assertEqual(_run(["_sync"]), (0, ""))
        sync.assert_called_once()

    def test_a_restart_an_older_core_did_not_record_is_adopted_once(self):
        state = State()
        state.set("install_dir", "/opt/ff")
        state.save()
        with mock.patch("myfox.refresh.sync_shortcut"):
            for ids in ["1:10"], ["2:20"]:
                with mock.patch("myfox.firefox.running_ids", return_value=ids):
                    _run(["_sync"])
        self.assertEqual(State().get("restart_pending"), ["1:10"])


class CommandCliTests(IsolatedStateCase):
    def test_json_when_not_installed_is_still_json(self):
        rc, out = _run(["command", "--json"])
        self.assertEqual((rc, json.loads(out)), (1, {"error": i18n.t("err_not_installed")}))


class RefreshCliTests(IsolatedStateCase):
    def test_json_when_not_installed_is_still_json(self):
        rc, out = _run(["refresh", "--json"])
        self.assertEqual((rc, json.loads(out)), (1, {"error": i18n.t("err_not_installed")}))

    def test_json_goes_to_the_json_run(self):
        state = State()
        state.set("install_dir", "/x/firefox")
        state.save()
        with mock.patch("myfox.refresh.run_json", return_value=0) as run_json, \
             mock.patch("myfox.refresh.run", side_effect=AssertionError):
            self.assertEqual(_run(["refresh", "--json", "--force"])[0], 0)
        self.assertTrue(run_json.call_args.kwargs["force"])



class WhyTests(IsolatedStateCase):
    def test_prints_the_logo_without_being_installed(self):
        rc, out = _run(["why"])
        self.assertEqual((rc, out), (0, cli.LOGO.read_text(encoding="utf-8")))

    def test_is_not_in_the_help(self):
        _rc, out = _run(["help"])
        self.assertNotIn("why", out)


if __name__ == "__main__":
    unittest.main()
