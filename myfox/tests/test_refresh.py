from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from myfox import addons, apply, core, i18n, refresh, tweaks
from myfox.state import State
from myfox.ui import task_plain, task_tui
from picotui.defs import KEY_ENTER, KEY_ESC

from ._helpers import IsolatedStateCase, firefox_store, only_linux
from .test_form_tui import _drive


def _latest(tweaks="151.3", core="core-5", changes=("Rounded popup menus",), themes="themes-20261001000000",
            ddblm="ddblm-20261001000000", entry=None):
    return {"entry": entry or {}, "tweaks": tweaks, "core": core, "changes": list(changes), "themes": themes, "ddblm": ddblm}


@contextlib.contextmanager
def _releases(latest):
    """Stands in for both release lookups (core tag, tweaks release) and the
    tweaks changelog; an exception makes the lookups fail."""
    if isinstance(latest, Exception):
        with mock.patch("myfox.core.latest_release", side_effect=latest), \
             mock.patch("myfox.tweaks.latest_release", side_effect=latest), \
             mock.patch("myfox.addons.latest_themes_release", side_effect=latest), \
             mock.patch("myfox.apply.latest_ddblm_release", side_effect=latest):
            yield
        return
    release = tweaks.Release(latest["tweaks"], "https://x/a.tar.gz", "https://x/c.json") if latest["tweaks"] else None
    core_release = core.Release(latest["core"], "https://x/core.tar.gz", "https://x/core.json") if latest["core"] else None
    themes_release = addons.ThemesRelease(latest["themes"]) if latest["themes"] else None
    ddblm_release = apply.DdblmRelease(latest["ddblm"], "abc123") if latest["ddblm"] else None
    with mock.patch("myfox.core.latest_release", return_value=core_release), \
         mock.patch("myfox.tweaks.latest_release", return_value=release), \
         mock.patch("myfox.addons.latest_themes_release", return_value=themes_release), \
         mock.patch("myfox.apply.latest_ddblm_release", return_value=ddblm_release), \
         mock.patch("myfox.changelog.entries_since", return_value=[{"changes": latest["changes"], **latest["entry"]}]):
        yield


def _state(tweaks="151.2", core="core-5", themes="themes-20261001000000", ddblm="ddblm-20261001000000") -> State:
    state = State()
    state.set("ddblm_version", ddblm)
    state.set("tweaks_version", tweaks)
    state.set("core_version", core)
    state.set("themes_version", themes)
    state.set("profile_dir", "/p/myfox-1")
    return state


class PlanTests(IsolatedStateCase):
    def _check(self, force=False, **latest):
        with _releases(_latest(**latest)):
            return refresh.RefreshPlan.check(_state(), force=force)

    def test_only_tracks_with_a_new_tag_are_todo(self):
        plan = self._check()
        self.assertEqual([t.track.key for t in plan.todo], ["tweaks_version"])
        self.assertEqual(plan.todo[0].describe(), i18n.t("refresh_version_change", "151.2", "151.3"))

    def test_nothing_new_means_not_needed(self):
        self.assertFalse(self._check(tweaks="151.2").needed)

    def test_force_takes_everything(self):
        plan = self._check(force=True, tweaks="151.2")
        self.assertEqual(len(plan.todo), 4)
        self.assertEqual(plan.todo[0].describe(), "151.2")

    def test_an_older_release_is_not_an_update(self):
        self.assertFalse(self._check(tweaks="151.1", core="core-4").needed)

    def test_versions_show_without_the_tag_prefix(self):
        plan = self._check(core="core-6")
        core_track = next(t for t in plan.todo if t.track.key == "core_version")
        self.assertEqual(core_track.describe(), i18n.t("refresh_version_change", "5", "6"))

    def test_force_skips_a_track_with_no_release(self):
        plan = self._check(force=True, tweaks="151.2", core=None)
        self.assertEqual([t.track.key for t in plan.todo], ["tweaks_version", "themes_version", "ddblm_version"])

    def test_whats_new_comes_from_the_changelog(self):
        self.assertEqual(self._check(changes=["A", "B"]).changes, ["A", "B"])

    def test_long_whats_new_is_cut_with_a_count(self):
        plan = self._check(changes=[str(i) for i in range(12)])
        self.assertEqual(refresh.to_task(plan, self.fail).lines_shown(5), ["0", "1", "2", "3", i18n.t("refresh_more", 8)])

    def test_no_new_tweaks_means_no_whats_new_even_forced(self):
        self.assertEqual(self._check(force=True, tweaks="151.2").changes, [])

    def test_new_themes_are_a_track_of_their_own(self):
        plan = self._check(tweaks="151.2", themes="themes-20261101120000")
        self.assertEqual([t.track.key for t in plan.todo], ["themes_version"])
        self.assertEqual(plan.todo[0].describe(),
                         i18n.t("refresh_version_change", "2026-10-01 00:00", "2026-11-01 12:00"))

    def test_no_themes_track_without_the_tweaks(self):
        state = _state()
        state.set("tweaks", False)
        with _releases(_latest(themes="themes-20261101120000")):
            plan = refresh.RefreshPlan.check(state)
        self.assertNotIn("themes_version", [t.track.key for t in plan.tracks])

    def test_changed_bookmarklet_styling_is_a_track_of_its_own(self):
        plan = self._check(tweaks="151.2", ddblm="ddblm-20261015123456")
        self.assertEqual([t.track.key for t in plan.todo], ["ddblm_version"])
        self.assertEqual(plan.todo[0].describe(),
                         i18n.t("refresh_version_change", "2026-10-01 00:00", "2026-10-15 12:34"))

    def test_styling_updated_from_about_myfox_is_not_offered_again(self):
        state = _state()
        profile = self.tmp_path / "myfox-1"
        (profile / "chrome").mkdir(parents=True)
        (profile / "chrome" / "blm_panel.css").write_text(
            "/* Generated by BLM, version 20261015123456 (abc) */\n", encoding="utf-8")
        state.set("profile_dir", str(profile))
        with _releases(_latest(tweaks="151.2", ddblm="ddblm-20261015123456")):
            plan = refresh.RefreshPlan.check(state)
        self.assertEqual(plan.todo, [])

    def test_no_bookmarklets_track_when_they_were_not_installed(self):
        state = _state()
        state.set("opt_bl", False)
        with _releases(_latest(ddblm="ddblm-20261015123456")):
            plan = refresh.RefreshPlan.check(state)
        self.assertNotIn("ddblm_version", [t.track.key for t in plan.tracks])

    def test_pinned_tweaks_are_not_updated_but_forced_again(self):
        state = _state(tweaks="151.1")
        state.set(tweaks.PIN, "151.1")
        with _releases(_latest()):
            self.assertEqual(refresh.RefreshPlan.check(state).todo, [])
            forced = refresh.RefreshPlan.check(state, force=True)
        self.assertEqual(next(t for t in forced.todo if t.track.key == "tweaks_version").release.tag, "151.1")

    def test_check_failure_is_an_error(self):
        with _releases(OSError("rate limited")):
            plan = refresh.RefreshPlan.check(_state())
        self.assertEqual(plan.error, i18n.t("refresh_check_failed", "rate limited"))


class RunTests(IsolatedStateCase):
    def setUp(self):
        super().setUp()
        self.updated = []

    def update(self, plan, progress):
        progress("step…", 0.5)
        self.updated.append(plan)

    def _run(self, latest, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with _releases(latest), redirect_stdout(out), redirect_stderr(err):
            rc = refresh.run(_state(), update=self.update, **kwargs)
        return rc, out.getvalue(), err.getvalue()

    def test_no_updates_prints_a_line_and_shows_no_dialog(self):
        with mock.patch("myfox.ui.task_tui.run") as tui:
            rc, out, _err = self._run(_latest(tweaks="151.2"))
        self.assertEqual((rc, out.strip()), (0, i18n.t("refresh_none")))
        tui.assert_not_called()

    def test_no_updates_with_gui_is_a_notification(self):
        with mock.patch("myfox.ui.notify.send", return_value=True) as send:
            rc, out, _err = self._run(_latest(tweaks="151.2"), gui=True)
        send.assert_called_once_with(i18n.t("refresh_title"), i18n.t("refresh_none"))
        self.assertEqual((rc, out), (0, ""))

    def test_check_failure_returns_an_error(self):
        rc, _out, err = self._run(OSError("down"))
        self.assertEqual(rc, 1)
        self.assertIn(i18n.t("refresh_check_failed", "down"), err)

    def test_yes_updates_without_asking(self):
        with mock.patch("builtins.input", side_effect=AssertionError("asked")):
            rc, _out, _err = self._run(_latest(), noninteractive=True)
        self.assertEqual((rc, len(self.updated)), (0, 1))

    def test_force_with_yes_updates_everything_without_a_dialog(self):
        rc, _out, _err = self._run(_latest(tweaks="151.2"), noninteractive=True, force=True)
        self.assertEqual(len(self.updated[0].todo), 4)

    def test_tty_shows_the_tui_dialog(self):
        with mock.patch("myfox.ui._has_tty", return_value=True), \
             mock.patch("myfox.ui.task_tui.run", return_value=True) as tui:
            self.assertEqual(self._run(_latest())[0], 0)
        tui.assert_called_once()


class JsonTests(IsolatedStateCase):
    """`refresh --json`, what about:myfox runs: no questions, one JSON line."""

    def setUp(self):
        super().setUp()
        self.updated = []

    def _run(self, latest, update=None, **kwargs):
        out = io.StringIO()
        with _releases(latest), redirect_stdout(out), redirect_stderr(io.StringIO()), \
             mock.patch("myfox.refresh.sync_shortcut"), mock.patch("myfox.ui.task_tui.run", side_effect=AssertionError):
            rc = refresh.run_json(_state(), update=update or (lambda plan, progress: self.updated.append(plan)), **kwargs)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        return rc, json.loads(lines[0])

    def test_updates_and_says_what_and_that_firefox_must_restart(self):
        rc, answer = self._run(_latest(core="core-6"))
        self.assertEqual(rc, 0)
        self.assertEqual(answer, {"ok": True, "restart": True, "updated": [
            {"track": "tweaks", "from": "151.2", "to": "151.3"}, {"track": "core", "from": "5", "to": "6"}]})
        self.assertEqual(len(self.updated), 1)

    def test_nothing_new_updates_nothing(self):
        rc, answer = self._run(_latest(tweaks="151.2"))
        self.assertEqual((rc, answer, self.updated), (0, {"ok": True, "updated": [], "restart": False}, []))

    def test_a_restart_put_off_is_still_due(self):
        with mock.patch("myfox.refresh.restart_pending", return_value=True):
            _rc, answer = self._run(_latest(tweaks="151.2", core="core-6"))
            self.assertTrue(answer["restart"])
            _rc, answer = self._run(_latest(tweaks="151.2"))
            self.assertFalse(answer["restart"])

    def test_a_core_update_alone_needs_no_restart(self):
        _rc, answer = self._run(_latest(tweaks="151.2", core="core-6"))
        self.assertFalse(answer["restart"])

    def test_force_takes_every_track(self):
        _rc, answer = self._run(_latest(tweaks="151.2"), force=True)
        self.assertEqual([u["track"] for u in answer["updated"]], ["tweaks", "themes", "bookmarklets", "core"])

    def test_a_failed_check_or_update_is_an_error(self):
        rc, answer = self._run(OSError("down"))
        self.assertEqual((rc, answer), (1, {"error": i18n.t("refresh_check_failed", "down")}))

        def fail(plan, progress):
            raise OSError("disk full")
        rc, answer = self._run(_latest(), update=fail)
        self.assertEqual((rc, answer), (1, {"error": "disk full"}))


class CheckTests(IsolatedStateCase):
    """`refresh --check`: what an update would bring, saved for about:myfox."""

    def setUp(self):
        super().setUp()
        self.install = self.tmp_path / "firefox"
        self.install.mkdir()

    def _state(self):
        state = _state()
        state.set("install_dir", str(self.install))
        return state

    def _check(self, latest, as_json=True):
        out = io.StringIO()
        with _releases(latest), redirect_stdout(out), redirect_stderr(io.StringIO()), \
             mock.patch("myfox.tweaks.install", side_effect=AssertionError("installed")):
            rc = refresh.check(self._state(), as_json=as_json)
        return rc, out.getvalue()

    def test_says_and_saves_what_is_new_installing_nothing(self):
        rc, out = self._check(_latest(core="core-6"))
        self.assertEqual(rc, 0)
        found = json.loads(out)
        self.assertEqual(found["updates"], [
            {"track": "tweaks", "from": "151.2", "to": "151.3", "changes": ["Rounded popup menus"]},
            {"track": "core", "from": "5", "to": "6", "changes": ["Rounded popup menus"]}])
        self.assertRegex(found["checked"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(json.loads((self.install / refresh.UPDATES_FILE).read_text(encoding="utf-8")), found)

    def test_nothing_new_is_saved_too(self):
        _rc, out = self._check(_latest(tweaks="151.2"))
        self.assertEqual(json.loads(out)["updates"], [])

    def test_a_failed_check_keeps_the_saved_one(self):
        (self.install / refresh.UPDATES_FILE).write_text('{"checked": "x", "updates": []}\n', encoding="utf-8")
        rc, out = self._check(OSError("down"))
        self.assertEqual((rc, json.loads(out)), (1, {"error": i18n.t("refresh_check_failed", "down")}))
        self.assertIn('"checked": "x"', (self.install / refresh.UPDATES_FILE).read_text(encoding="utf-8"))

    def test_in_the_terminal_it_names_the_command_to_install(self):
        rc, out = self._check(_latest(), as_json=False)
        self.assertEqual(rc, 0)
        self.assertIn("Rounded popup menus", out)
        self.assertIn(i18n.t("refresh_check_install", "myfox refresh"), out)

    def test_an_update_takes_what_it_installed_out_of_the_saved_check(self):
        self._check(_latest(core="core-6"))
        refresh.forget_updates(self._state(), ["tweaks"])
        saved = json.loads((self.install / refresh.UPDATES_FILE).read_text(encoding="utf-8"))
        self.assertEqual([u["track"] for u in saved["updates"]], ["core"])


class RestartTests(IsolatedStateCase):
    """New tweaks apply when Firefox starts: a running one is offered a restart."""

    def _offer(self, running=True, since="151.2", current="151.2", **latest):
        state = _state(tweaks=current)
        state.set("install_dir", "/opt/ff")
        with _releases(_latest(**latest)):
            plan = refresh.RefreshPlan.check(state)
        with mock.patch("myfox.firefox.running_pids", return_value=[42] if running else []), \
             mock.patch.object(refresh, "RESTART_SINCE_TWEAKS", since):
            return plan, refresh.restart_offer(plan, state)

    def test_running_firefox_with_restart_capable_tweaks_is_offered_one(self):
        plan, restart = self._offer()
        with mock.patch("myfox.firefox.request_restart") as request:
            restart()
        request.assert_called_once_with(Path("/opt/ff"))
        task = refresh.to_task(plan, lambda plan, progress: None, restart)
        self.assertEqual([(o.label, o.value) for o in task.options], [(i18n.t("refresh_restart_firefox"), True)])

    def test_not_offered_without_a_running_firefox(self):
        self.assertIsNone(self._offer(running=False)[1])

    def test_not_offered_when_running_tweaks_predate_the_handler(self):
        self.assertIsNone(self._offer(since="151.3", current="151.2", tweaks="151.4")[1])

    def test_not_offered_for_tweaks_that_need_none(self):
        self.assertIsNone(self._offer(entry={"restart": False})[1])
        self.assertIsNone(self._offer(entry={"restart": False}, core="core-6")[1])
        self.assertIsNotNone(self._offer(entry={"restart": False}, ddblm="ddblm-20261015123456")[1])

    def test_forced_tweaks_are_offered_one(self):
        with _releases(_latest(entry={"restart": False})):
            plan = refresh.RefreshPlan.check(_state(), force=True)
        self.assertTrue(next(t for t in plan.todo if t.track.key == "tweaks_version").restart)

    def test_a_core_changelog_has_no_say(self):
        plan, restart = self._offer(tweaks="151.2", core="core-6", entry={"restart": True})
        self.assertIsNone(restart)

    def test_not_offered_for_a_core_only_update(self):
        self.assertIsNone(self._offer(tweaks="151.2", core="core-6")[1])

    def test_restart_comes_after_the_update_and_only_if_ticked(self):
        plan, _restart = self._offer()
        calls = []
        task = refresh.to_task(plan, lambda plan, progress: calls.append("update"), lambda: calls.append("restart"))
        task.run(lambda message, fraction: None)
        self.assertTrue(task.closes())
        task.options[0].value = False
        task.run(lambda message, fraction: None)
        self.assertEqual(calls, ["update", "restart", "update"])
        self.assertFalse(task.closes())


class RestartPendingTests(IsolatedStateCase):
    """A restart put off is due while a Firefox from before the update runs."""

    def _apply(self, ids, entry=None):
        with _releases(_latest(entry=entry)):
            plan = refresh.RefreshPlan.check(State())
        with mock.patch("myfox.tweaks.install", return_value="151.3"), mock.patch("myfox.apply.reapply_tweaks"), \
             mock.patch("myfox.firefox.running_ids", return_value=ids):
            refresh.apply_updates(plan, lambda message, fraction: None)

    def setUp(self):
        super().setUp()
        state = _state()
        state.set("install_dir", "/opt/ff")
        state.save()

    def _pending(self, ids):
        with mock.patch("myfox.firefox.running_ids", return_value=ids):
            return refresh.restart_pending(State())

    def test_until_those_processes_are_gone(self):
        self.assertFalse(self._pending(["1:10"]))
        self._apply(["1:10", "2:11"])
        self.assertTrue(self._pending(["2:11", "3:12"]))
        self.assertFalse(self._pending(["1:99", "3:12"]))  # the pid, given out again
        self.assertFalse(self._pending([]))

    def test_an_update_that_needs_none_leaves_it_as_it_was(self):
        self._apply(["1:10"], entry={"restart": False})
        self.assertFalse(self._pending(["1:10"]))
        state = State()
        state.set(refresh.RESTART_PENDING, ["1:10"])
        state.set("tweaks_version", "151.2")
        state.save()
        self._apply(["1:10"], entry={"restart": False})
        self.assertTrue(self._pending(["1:10"]))

    def test_the_next_update_offers_it(self):
        self._apply(["1:10"])
        with _releases(_latest(core="core-6")):
            plan = refresh.RefreshPlan.check(State())
        for ids, offered in (["1:10"], True), (["5:50"], False):
            with mock.patch("myfox.firefox.running_ids", return_value=ids), \
                 mock.patch("myfox.firefox.running_pids", return_value=[1]), \
                 mock.patch.object(refresh, "RESTART_SINCE_TWEAKS", "151.2"):
                self.assertEqual(refresh.restart_offer(plan, State()) is not None, offered)


class ChangelogOpenerTests(IsolatedStateCase):
    def _opener(self, version="159.3", **extra):
        state = _state(tweaks=version)
        state.set("install_dir", "/opt/ff")
        for key, value in extra.items():
            state.set(key, value)
        return refresh.changelog_opener(state)

    def test_opens_about_myfox_in_this_install(self):
        with mock.patch("myfox.firefox.open_url") as open_url:
            self._opener()()
        open_url.assert_called_once_with(Path("/opt/ff"), "about:myfox#changelog")

    def test_none_when_the_installed_tweaks_predate_about_myfox(self):
        self.assertIsNone(self._opener(version="159.2"))

    def test_none_without_the_tweaks(self):
        self.assertIsNone(self._opener(tweaks=False))
        self.assertIsNone(self._opener(profile_dir=None))


class TuiDialogTests(IsolatedStateCase):
    def _plan(self):
        with _releases(_latest()):
            return refresh.RefreshPlan.check(_state())

    def test_enter_updates_then_closes(self):
        updated = []
        with _drive([KEY_ENTER, KEY_ENTER]), mock.patch("myfox.ui.task_tui._ensure_screen"):
            self.assertTrue(task_tui.run(refresh.to_task(self._plan(), lambda plan, progress: updated.append(plan))))
        self.assertEqual(len(updated), 1)

    def test_escape_cancels(self):
        with _drive([KEY_ESC]), mock.patch("myfox.ui.task_tui._ensure_screen"):
            self.assertFalse(task_tui.run(refresh.to_task(self._plan(), lambda plan, progress: self.fail("updated"))))


class ApplyUpdatesTests(IsolatedStateCase):
    def test_tweaks_are_installed_applied_and_recorded(self):
        state = _state()
        state.set("install_dir", "/opt/firefox")
        state.set("profile_dir", "/p/myfox-1")
        state.save()
        with _releases(_latest()):
            plan = refresh.RefreshPlan.check(State())
        with mock.patch("myfox.tweaks.install", return_value="151.3") as install, \
             mock.patch("myfox.apply.reapply_tweaks") as reapply:
            refresh.apply_updates(plan, lambda message, fraction: None)
        install.assert_called_once_with(plan.todo[0].release)
        self.assertEqual(reapply.call_args.args[:2], (Path("/opt/firefox"), [Path("/p/myfox-1")]))
        self.assertEqual(State().get("tweaks_version"), "151.3")

    def test_core_is_replaced_last_and_recorded(self):
        state = _state()
        state.set("install_dir", "/opt/firefox")
        state.save()
        with _releases(_latest(core="core-6")):
            plan = refresh.RefreshPlan.check(State())
        order, messages = [], []
        with mock.patch("myfox.tweaks.install", side_effect=lambda r: order.append("tweaks") or "151.3"), \
             mock.patch("myfox.apply.reapply_tweaks"), \
             mock.patch("myfox.core.install", side_effect=lambda r: order.append("core") or r.tag), \
             mock.patch("myfox.refresh.sync_from_new_core", side_effect=lambda state: order.append("shortcut")):
            refresh.apply_updates(plan, lambda message, fraction: messages.append(message))
        # The shortcut from the new core's templates, once it's in place.
        self.assertEqual(order, ["tweaks", "core", "shortcut"])
        self.assertIn(i18n.t("progress_refresh_core_download", "6"), messages)  # no "core-" prefix
        self.assertEqual(State().get("core_version"), "core-6")


class ApplyThemesTests(IsolatedStateCase):
    def _apply(self, force=False, **latest):
        state = _state()
        state.set("install_dir", "/opt/firefox")
        state.save()
        with _releases(_latest(tweaks="151.2", **latest)):
            plan = refresh.RefreshPlan.check(State(), force=force)
        with mock.patch("myfox.addons.fetch_themes", return_value=("themes-20261101120000", [])) as fetch, \
             mock.patch("myfox.tweaks.install", return_value="151.2"), mock.patch("myfox.apply.reapply_tweaks"), \
             mock.patch("myfox.core.install", return_value="core-5"), mock.patch("myfox.refresh.sync_from_new_core"), \
             mock.patch("myfox.apply.apply_bookmarklets", return_value="ddblm-20261001000000"):
            refresh.apply_updates(plan, lambda message, fraction: None)
        return fetch

    def test_new_themes_are_fetched_into_the_profile_and_recorded(self):
        fetch = self._apply(themes="themes-20261101120000")
        self.assertEqual(fetch.call_args.args, (Path("/p/myfox-1"),))
        self.assertEqual(fetch.call_args.kwargs, {"tag": "themes-20261101120000", "current": "themes-20261001000000"})
        self.assertEqual(State().get("themes_version"), "themes-20261101120000")

    def test_force_downloads_even_the_recorded_release(self):
        self.assertIsNone(self._apply(force=True).call_args.kwargs["current"])

    def test_into_every_myfox_profile(self):
        other = firefox_store() / "myfox-2"
        other.mkdir(parents=True)
        (other / "prefs.js").touch()
        (other / ".myfox").touch()
        (other / ".myfox-created").touch()
        fetch = self._apply(themes="themes-20261101120000")
        self.assertEqual([c.args for c in fetch.call_args_list], [(Path("/p/myfox-1"),), (other,)])


class ApplyDdblmTests(IsolatedStateCase):
    def _apply(self, force=False, **latest):
        state = _state()
        state.set("install_dir", "/opt/firefox")
        state.save()
        with _releases(_latest(tweaks="151.2", **latest)):
            plan = refresh.RefreshPlan.check(State(), force=force)
        with mock.patch("myfox.apply.apply_bookmarklets", return_value="ddblm-20261015123456") as fetch, \
             mock.patch("myfox.addons.fetch_themes", return_value=("themes-20261001000000", [])), \
             mock.patch("myfox.tweaks.install", return_value="151.2"), mock.patch("myfox.apply.reapply_tweaks"), \
             mock.patch("myfox.core.install", return_value="core-5"), mock.patch("myfox.refresh.sync_from_new_core"):
            refresh.apply_updates(plan, lambda message, fraction: None)
        return fetch

    def test_changed_styling_is_fetched_from_that_commit_and_recorded(self):
        fetch = self._apply(ddblm="ddblm-20261015123456")
        self.assertEqual(fetch.call_args.args, (Path("/p/myfox-1"),))
        self.assertEqual(fetch.call_args.kwargs, {"release": apply.DdblmRelease("ddblm-20261015123456", "abc123"),
                                                  "current": "ddblm-20261001000000", "force": False})
        self.assertEqual(State().get("ddblm_version"), "ddblm-20261015123456")

    def test_force_downloads_even_the_recorded_version(self):
        self.assertTrue(self._apply(force=True).call_args.kwargs["force"])


class SyncShortcutTests(IsolatedStateCase):
    def test_every_run_brings_the_shortcut_up_to_date_first(self):
        state = _state()
        state.set("install_dir", str(self.tmp_path))
        with _releases(_latest(tweaks="151.2")), redirect_stdout(io.StringIO()), \
             mock.patch("myfox.desktop.write_entry") as write:
            refresh.run(state)
        write.assert_called_once()
        self.assertEqual(write.call_args.args[0], self.tmp_path)

    @only_linux  # the Windows launcher comes with the Start menu shortcuts
    def test_after_a_core_update_the_new_core_syncs_in_its_own_process(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as run, \
             mock.patch("myfox.refresh.sync_shortcut") as in_process:
            refresh.sync_from_new_core(State())
        self.assertEqual(run.call_args.args[0][1:], [refresh.SYNC_COMMAND])
        self.assertTrue(run.call_args.args[0][0].endswith("/bin/myfox"))
        in_process.assert_not_called()

    def test_if_the_new_core_cant_run_the_old_code_syncs(self):
        for outcome in (mock.Mock(returncode=1), FileNotFoundError("gone")):
            with mock.patch("subprocess.run", **({"side_effect": outcome} if isinstance(outcome, Exception)
                                                 else {"return_value": outcome})), \
                 mock.patch("myfox.refresh.sync_shortcut") as in_process:
                refresh.sync_from_new_core(State())
            in_process.assert_called_once()

    def test_no_install_dir_writes_nothing(self):
        with mock.patch("myfox.desktop.write_entry") as write:
            refresh.sync_shortcut(State())
        write.assert_not_called()


class PlainDialogTests(IsolatedStateCase):
    def test_without_yes_it_shows_whats_new_and_the_command(self):
        with _releases(_latest()):
            plan = refresh.RefreshPlan.check(_state())
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            t = refresh.to_task(plan, lambda plan, progress: self.fail("updated"))
            self.assertFalse(task_plain.run(t, confirmed=False))
        self.assertIn("Rounded popup menus", out.getvalue())
        self.assertIn(i18n.t("needs_yes_refresh", "myfox refresh -y"), err.getvalue())


if __name__ == "__main__":
    unittest.main()
