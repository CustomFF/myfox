from __future__ import annotations

import io
import os
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from myfox import __main__, __version__, i18n, markdown, online_help

from ._helpers import IsolatedStateCase

PAGE = """Intro with `code` and [a page](Profiles).

| Command | Action |
|---|---|
| `myfox a\\|b` | does [something](Updating) |

## Reinstalling

Text [beta](#switching), [update](Updating#tweaks-version), [site](https://example.org), [files](Files-and-directories).

```bash
# not a heading
myfox reinstall   # why
```

### Switching

- one
  more
- two

## Completion

Last.
"""


class MarkdownTests(unittest.TestCase):
    def test_every_line_fits_the_width(self):
        text = "\n\n".join(["word " * 40, "- item " * 10 + "x" * 90,
                            "| a | b | c |\n|---|---|---|\n| " + "long " * 20 + " | " + "y" * 50 + " | z |"])
        for width in (20, 33, 80):
            for line in markdown.render(text, width):
                self.assertLessEqual(len(line), width)

    def test_nothing_is_lost_in_a_narrow_table(self):
        out = "".join(markdown.render("| a | b | c |\n|---|---|---|\n| first | second | third |", 20))
        for word in ("first", "second", "third"):
            self.assertIn(word, out.replace(" ", ""))

    def test_an_escaped_bar_stays_in_its_cell(self):
        self.assertIn("myfox a|b  does something", markdown.render(PAGE, 80))

    def test_colors_only_if_asked_for(self):
        self.assertNotIn("\033", "\n".join(markdown.render(PAGE, 80)))
        self.assertIn("\033[36mmyfox reinstall", "\n".join(markdown.render(PAGE, 80, color=True)))

    def test_the_pages_own_control_characters_never_get_out(self):
        out = "\n".join(markdown.render("a\x1b]0;t\x07b\x9b31m‮c\r\n\n```\n\x1b[2J\n```", 80, color=True))
        self.assertNotIn("\x1b]", out)
        self.assertNotIn("\x1b[2J", out)
        for char in "\x07\x9b‮\r":
            self.assertNotIn(char, out)

    def test_a_section_with_its_subsections(self):
        text = markdown.section(PAGE, "reinstalling")
        self.assertIn("# not a heading", text)
        self.assertIn("### Switching", text)
        self.assertNotIn("Completion", text)
        self.assertIsNone(markdown.section(PAGE, "gone"))

    def test_anchors_as_github_makes_them(self):
        self.assertEqual(markdown.slug("Переход на бету"), "переход-на-бету")
        self.assertEqual(markdown.slug("What's `new`?"), "whats-new")

    def test_list_items_keep_their_lines_together(self):
        out = markdown.render(PAGE, 80)
        self.assertIn("  • one more", out)
        self.assertIn("  • two", out)


class OnlineHelpTests(IsolatedStateCase):
    def setUp(self):
        super().setUp()
        self.newest = f"core-{__version__}"
        self.fetched: list[str] = []
        self.page: str | Exception = PAGE

        def fetch(page):
            self.fetched.append(page)
            if isinstance(self.page, Exception):
                raise self.page
            return self.page

        for target, side_effect in (("myfox.online_help.fetch", fetch),
                                    ("myfox.version.find_latest_tag", lambda *_a: self.newest)):
            patcher = mock.patch(target, side_effect=side_effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(i18n.load)

    def _main(self, *argv: str, lang: str = "en_US.UTF-8") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        env = {"LANGUAGE": "", "LC_ALL": lang}
        with mock.patch.dict(os.environ, env), redirect_stdout(out), redirect_stderr(err):
            code = __main__.main(["help", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_russian_only_for_russian(self):
        for lang, page in (("ru_RU.UTF-8", "Профили"), ("en_US.UTF-8", "Profiles"), ("de_DE.UTF-8", "Profiles"),
                           ("C", "Profiles")):
            self._main("--online", "profile", lang=lang)
            self.assertEqual(self.fetched.pop(), page)

    def test_every_topic_has_both_languages_and_is_a_command(self):
        self.assertTrue(all(set(places) == {"en", "ru"} for places in online_help.TOPICS.values()))
        commands = set(__main__.build_parser()._subparsers._group_actions[0].choices) | {"browser"}
        self.assertEqual(set(online_help.NAMES), commands - {"help"})

    def test_a_topic_shows_its_section(self):
        code, out, _ = self._main("--online", "reinstall")
        self.assertEqual((code, self.fetched), (0, ["Commands"]))
        self.assertIn("Reinstalling", out)
        self.assertNotIn("Intro", out)
        self.assertNotIn("Last.", out)

    def test_a_renamed_heading_shows_the_whole_page(self):
        self.page = "Intro\n\n## Something else\n"
        self.assertIn("Intro", self._main("--online", "reinstall")[1])

    def test_links_name_the_command_that_shows_them(self):
        out = " ".join(self._main("--online", "reinstall")[1].split())
        self.assertIn("update (myfox help --online tweaks)", out)
        self.assertIn("site (https://example.org)", out)
        self.assertIn("(https://github.com/CustomFF/myfox/wiki/Files-and-directories)", out)

    def test_not_a_terminal_gets_plain_text(self):
        self.assertNotIn("\033", self._main("--online")[1])

    def test_an_older_myfox_is_told_so(self):
        self.assertNotIn(__version__, self._main("--online")[1])
        self.newest = "core-999.0"
        note = i18n.t("help_for_newer", "999.0", __version__, "myfox refresh")
        self.assertIn(note, " ".join(self._main("--online")[1].split("\n\n")[0].split()))

    def test_without_the_wiki_the_short_help(self):
        self.page = urllib.error.URLError("no network")
        code, out, err = self._main("--online", "refresh")
        self.assertEqual(code, 1)
        self.assertIn("no network", err)
        self.assertIn("https://github.com/CustomFF/myfox/wiki/Updating", err)
        self.assertIn("myfox reinstall", out)

    def test_offline_help_of_a_command_is_its_flags(self):
        with self.assertRaises(SystemExit) as stop:
            self._main("reinstall")
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(self.fetched, [])
        self.assertEqual(self._main("browser")[0], 0)


class PagerTests(unittest.TestCase):
    def _page(self, keys: list[bytes]) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            online_help._page([f"line{i}" for i in range(10)], 5, read=lambda: keys.pop(0))
        self.assertEqual(keys, [])
        return out.getvalue()

    def test_a_screen_per_key_to_the_end(self):
        self.assertIn("line9", self._page([b" ", b"\r"]))

    def test_q_stops(self):
        for key in (b"q", b"\x1b", b"\x03"):
            out = self._page([key])
            self.assertIn("line3", out)
            self.assertNotIn("line4", out)
