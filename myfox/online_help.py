"""`myfox help --online [topic]`: the wiki's pages in the terminal, in
Russian if the interface is, else in English."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.parse

from . import __version__, changelog, i18n, markdown, net, version
from .ui import console

WIKI_RAW = "https://raw.githubusercontent.com/wiki/CustomFF/myfox"
WIKI = "https://github.com/CustomFF/myfox/wiki"
MAX_PAGE = 1024 * 1024
# Someone waits for this one: fewer tries than an install makes.
RETRY_DELAYS = (1,)
# How long the page may wait for the newest version to become known.
VERSION_TIMEOUT = 3
# A wider text is hard to read.
MAX_WIDTH = 100

# topic -> language -> (page, heading's anchor or ""); "" is `help --online` itself.
TOPICS: dict[str, dict[str, tuple[str, str]]] = {
    "": {"en": ("Commands", ""), "ru": ("Команды", "")},
    "browser": {"en": ("Commands", "starting-firefox"), "ru": ("Команды", "запуск-firefox")},
    "refresh": {"en": ("Updating", ""), "ru": ("Обновление", "")},
    "reinstall": {"en": ("Commands", "reinstalling"), "ru": ("Команды", "переустановка")},
    "uninstall": {"en": ("Uninstalling", ""), "ru": ("Удаление", "")},
    "command": {"en": ("The-firefox-shell-command", ""), "ru": ("Команда-оболочки-firefox", "")},
    "profile": {"en": ("Profiles", ""), "ru": ("Профили", "")},
    "tweaks": {"en": ("Updating", "tweaks-version"), "ru": ("Обновление", "версия-твиков")},
    "completion": {"en": ("Commands", "completion"), "ru": ("Команды", "автодополнение")},
}
NAMES = [topic for topic in TOPICS if topic]


def _lang() -> str:
    return "ru" if i18n.current_lang == "ru" else "en"


def command(topic: str) -> str:
    return f"myfox help --online {topic}".rstrip()


def page_url(page: str, anchor: str = "") -> str:
    return f"{WIKI}/{urllib.parse.quote(page)}" + (f"#{urllib.parse.quote(anchor)}" if anchor else "")


def fetch(page: str) -> str:
    """The page's Markdown. Raises OSError."""
    url = f"{WIKI_RAW}/{urllib.parse.quote(page)}.md"
    with net.urlopen(net.request(url), RETRY_DELAYS) as resp:
        return resp.read(MAX_PAGE).decode("utf-8", "replace")


def _newest_version(found: list[str]) -> None:
    try:
        tag = version.find_latest_tag(version.CORE_TAG_RE)
    except Exception:  # only a hint: nothing may come of it
        return
    if tag:
        found.append(tag)


def _link(topic: str):
    """What stands for a link: the command that shows it, a URL, or only
    the text (in a table, or within the page shown)."""
    lang = _lang()
    here = TOPICS[topic][lang]

    def show(text: str, target: str, table: bool) -> str:
        if target.startswith(("https://", "http://")):
            return text if table or text == target else f"{text} ({target})"
        page, _, anchor = urllib.parse.unquote(target).partition("#")
        if table or page in ("", here[0]) and not here[1]:
            return text
        places = {places[lang]: name for name, places in TOPICS.items()}
        name = places.get((page or here[0], anchor), places.get((page or here[0], "")))
        if name == topic:
            return text
        return f"{text} ({page_url(page, anchor) if name is None else command(name)})"

    return show


def _page(lines: list[str], rows: int, read=None) -> None:
    """A screen at a time: any key for the next one, q or Esc to stop. For
    where there's no less; reading keys goes through console.py, which
    copes with Windows."""
    step, prompt = max(rows - 1, 1), i18n.t("help_more")
    for start in range(0, len(lines), step):
        print("\n".join(lines[start:start + step]), flush=True)
        if start + step >= len(lines):
            return
        print(prompt, end="", flush=True)
        key = (read or _read_key)()
        print("\r" + " " * len(prompt) + "\r", end="", flush=True)
        if key[:1] in (b"q", b"Q", b"\x03", b"\x1b"):
            return


def _read_key() -> bytes:
    console.raw_on()
    try:
        return console.read()
    finally:
        console.raw_off()


def _pager() -> list[str] | None:
    """The program to page with, if any (none on Windows: what is there
    either doesn't know UTF-8 or isn't there)."""
    if os.name == "nt":
        return None
    try:
        args = shlex.split(os.environ.get("PAGER") or "less")
    except ValueError:
        return None
    if not args or not shutil.which(args[0]):
        return None
    return args + ["-R"] if os.path.basename(args[0]) == "less" else args


def _show(lines: list[str]) -> None:
    rows = console.size()[1]
    if len(lines) < rows or not sys.stdin.isatty():
        print("\n".join(lines))
        return
    pager = _pager()
    if pager:
        try:
            proc = subprocess.Popen(pager, stdin=subprocess.PIPE, env={"LESS": "FRX", **os.environ})
        except OSError:
            pager = None
    if not pager:
        _page(lines, rows)
        return
    try:
        proc.stdin.write(("\n".join(lines) + "\n").encode(sys.stdout.encoding or "utf-8", "replace"))
        proc.stdin.close()
    except OSError:  # quit before reading it all
        pass
    while True:
        try:
            proc.wait()
            return
        except KeyboardInterrupt:  # less's own key
            pass


def run(topic: str = "") -> int:
    """1 if the wiki can't be reached (the caller then shows the short help)."""
    page, anchor = TOPICS[topic][_lang()]
    newest: list[str] = []
    asking = threading.Thread(target=_newest_version, args=(newest,), daemon=True)
    asking.start()
    try:
        text = fetch(page)
    except OSError as exc:
        missing = isinstance(exc, urllib.error.HTTPError) and exc.code == 404
        reason = i18n.t("help_no_page") if missing else getattr(exc, "reason", exc)
        print(i18n.t("help_offline", reason, page_url(page, anchor)), file=sys.stderr)
        return 1
    asking.join(VERSION_TIMEOUT)

    # A renamed heading: the whole page rather than nothing.
    text = (markdown.section(text, anchor) if anchor else None) or text
    tty = sys.stdout.isatty()
    color = tty and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb" and console.enable_colors()
    width = min(console.size()[0] - 1, MAX_WIDTH) if tty else 80
    lines = markdown.render(text, width, color, _link(topic))
    if newest and changelog.is_newer(newest[0], __version__):
        note = i18n.t("help_for_newer", changelog.display(newest[0]), __version__, "`myfox refresh`")
        lines = markdown.render(note, width, color) + [""] + lines
    footer = page_url(page, anchor)
    if not topic:
        footer = i18n.t("help_topics", f"`{command('')} <{'|'.join(NAMES)}>`") + f"\n\n{footer}"
    lines += [""] + markdown.render(footer, width, color)
    # An encoding without some character must not break the help.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        _show(lines) if tty else print("\n".join(lines))
        sys.stdout.flush()
    except BrokenPipeError:  # | head
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    return 0
