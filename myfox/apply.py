"""Copies the tweaks (autoconfig/ into the install, chrome/ into the
profile) and the bookmarklet styling. Bookmarklets are a separate project
(ddblm): this only copies its built CSS and icons.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import net, paths, version

DDBLM_REPO = "CustomFF/ddblm"
DDBLM_BRANCH = "master"
DDBLM_RAW = f"https://raw.githubusercontent.com/{DDBLM_REPO}"


def apply_autoconfig(install_dir: Path) -> None:
    _copy_autoconfig(install_dir)
    # Firefox stages an update into <install>/updated, a copy of the install
    # as it was then, and on the next start swaps it in for the install:
    # tweaks applied in between would go back to the older ones. They go
    # into the staged copy too.
    staged = install_dir / "updated"
    if staged.is_dir():
        _copy_autoconfig(staged)


# Next to what is replaced, so on the same filesystem.
_SWAP_PREFIX = ".myfox-swap-"


def _rename(src: Path, dest: Path) -> None:
    """On Windows, files just written may be held for a moment (an antivirus
    reading them): tried again a few times."""
    for delay in (0.1, 0.3, 0.6, 1.0) if os.name == "nt" else ():
        try:
            src.rename(dest)
            return
        except PermissionError:
            time.sleep(delay)
    src.rename(dest)


def _replace_dir(src: Path, dest: Path) -> None:
    """Puts a copy of src in place of dest once it is complete. OSError
    leaves dest as it was (Windows won't rename a directory with a file
    open in it)."""
    tmp = Path(tempfile.mkdtemp(dir=dest.parent, prefix=_SWAP_PREFIX))
    new, old = tmp / "new", tmp / "old"
    try:
        shutil.copytree(src, new)
        replaced = os.path.lexists(dest)
        if replaced:
            _rename(dest, old)
        try:
            _rename(new, dest)
        except OSError:
            if replaced:
                _rename(old, dest)
            raise
    finally:
        # Earlier leftovers too. Not while the old copy, if it couldn't be
        # put back, is the only one.
        if os.path.lexists(dest) or not os.path.lexists(old):
            for left in dest.parent.glob(f"{_SWAP_PREFIX}*"):
                shutil.rmtree(left, ignore_errors=True)


def _copy_autoconfig(install_dir: Path) -> None:
    src = paths.autoconfig_dir()
    # First: it's what may fail, and the rest would then belong to other modules.
    _replace_dir(src / "myfox", install_dir / "myfox")
    (install_dir / "defaults" / "pref").mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "autoconfig.js", install_dir / "defaults" / "pref" / "autoconfig.js")
    shutil.copy2(src / "myfox.cfg", install_dir / "myfox.cfg")
    # Older installs had firefox.cfg; autoconfig.js no longer points at it.
    (install_dir / "firefox.cfg").unlink(missing_ok=True)


# In the profile's chrome/: the directories the tweaks last put there.
CHROME_DIRS_FILE = ".myfox-dirs"
# What the tweaks shipped before that list was kept.
_CHROME_DIRS_BEFORE = ("agent", "user", "author", "themed")


def _chrome_dirs_applied(c_dir: Path) -> list[str]:
    try:
        text = (c_dir / CHROME_DIRS_FILE).read_text(encoding="utf-8")
    except OSError:
        return list(_CHROME_DIRS_BEFORE)
    # Plain names only: the list is ours, but rmtree goes by it.
    return [n for n in text.split() if n not in (".", "..") and "/" not in n]


def apply_chrome(profile_dir: Path) -> bool:
    """Returns True the one time it backs up a pre-existing userChrome.css
    (the caller decides how to tell the user)."""
    src = paths.chrome_dir()
    c_dir = profile_dir / "chrome"
    c_dir.mkdir(parents=True, exist_ok=True)

    marker = profile_dir / ".myfox"
    existing = c_dir / "userChrome.css"
    backup = c_dir / "userChrome.css.myfox-backup"
    backed_up = False
    if not marker.is_file() and existing.is_file() and not backup.is_file():
        shutil.copy2(existing, backup)
        backed_up = True

    # Every directory the tweaks ship (agent/, user/, author/, ...), so a
    # new one needs no change here. Replaced wholesale, not merged: a file
    # dropped from a newer version (or the single-file agent_overrides.css
    # of very old installs) shouldn't linger and get registered by myfox.cfg.
    (c_dir / "agent_overrides.css").unlink(missing_ok=True)
    shipped = sorted(p.name for p in src.iterdir() if p.is_dir())
    # A directory only an earlier (or later: myfox tweaks use) version
    # shipped goes too, or myfox.cfg would register its sheets. Only ours:
    # the user may keep folders of their own in chrome/.
    for name in set(_chrome_dirs_applied(c_dir)) - set(shipped):
        shutil.rmtree(c_dir / name, ignore_errors=True)
    for name in shipped:
        _replace_dir(src / name, c_dir / name)
    (c_dir / CHROME_DIRS_FILE).write_text("".join(f"{name}\n" for name in shipped), encoding="utf-8")
    shutil.copy2(src / "userChrome.css", c_dir / "userChrome.css")

    # myfox.cfg checks this marker first and refuses to touch any profile
    # without it (see docs/logic.md, profile locality).
    marker.touch()
    return backed_up


def _user_pref(profile_dir: Path, name: str, value: str) -> None:
    """Pre-seeds a pref into user.js – a fresh profile hasn't run Firefox
    yet to have a prefs.js of its own. Idempotent: replaces an existing
    line for the pref instead of piling up duplicates on repeat installs
    against the same profile. `value` is the JavaScript literal."""
    f = profile_dir / "user.js"
    lines = []
    if f.is_file():
        lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if not ln.startswith(f'user_pref("{name}"')]
    lines.append(f'user_pref("{name}", {value});')
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_theme_pref(profile_dir: Path, theme: str) -> None:
    _user_pref(profile_dir, "myfox.theme", f'"{theme}"')


def profile_theme(profile_dir: Path) -> str | None:
    """The theme this profile was given (an import picks its own), if any."""
    try:
        text = (profile_dir / "user.js").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r'^user_pref\("myfox\.theme", "(dark|light)"\);', text, re.M)
    return m.group(1) if m else None


def apply_doh_off(profile_dir: Path) -> None:
    """The tweaks turn on DNS over HTTPS at a profile's first start, unless
    this says not to."""
    _user_pref(profile_dir, "myfox.doh", "false")


# `./blm build` stamps the CSS's first line with its build time, kept
# while neither the CSS nor an icon changes: that is the version.
_DDBLM_VERSION_RE = re.compile(r"^/\* Generated by BLM, version (\d{14}) ")
# The bookmarklets' code, for the tweaks to bring the bookmarks up to date
# (ddblm's SPEC.md). Its own stamp, of the same shape: it moves when only
# a bookmarklet's code does.
DDBLM_CODE = "blm_bookmarklets.json"
_DDBLM_CODE_VERSION_RE = re.compile(r"(\d{14}) ")


def _code_stamp(text: str) -> str | None:
    try:
        found = json.loads(text).get("version")
    except (ValueError, AttributeError):
        return None
    m = _DDBLM_CODE_VERSION_RE.match(found) if isinstance(found, str) else None
    return m[1] if m else None


def _newest_tag(*stamps: str | None) -> str | None:
    found = [s for s in stamps if s]
    return f"ddblm-{max(found)}" if found else None


@dataclass(frozen=True)
class DdblmRelease:
    tag: str  # "ddblm-<build time>", so it compares like the other tracks
    sha: str


def latest_ddblm_release() -> DdblmRelease | None:
    """ddblm has no releases: at master's newest commit, the newer stamp of
    its CSS and of its bookmarklets' code says its version. None if master
    has no stamped CSS; OSError when GitHub can't be asked."""
    sha = version.refs(DDBLM_REPO).get(f"refs/heads/{DDBLM_BRANCH}")
    if sha is None:
        return None
    try:
        with net.urlopen(net.request(f"{DDBLM_RAW}/{sha}/docs/blm_panel.css")) as resp:
            first = resp.readline().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    m = _DDBLM_VERSION_RE.match(first)
    if not m:
        return None
    try:
        with net.urlopen(net.request(f"{DDBLM_RAW}/{sha}/docs/{DDBLM_CODE}")) as resp:
            code = _code_stamp(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code != 404:  # a ddblm from before it
            raise
        code = None
    return DdblmRelease(_newest_tag(m[1], code), sha)


def profile_ddblm(profile_dir: Path) -> str | None:
    """The ddblm version the profile's CSS (and the code beside it) carries:
    about:myfox can update them on its own, so this, not only the recorded
    one, says what's there."""
    c_dir = profile_dir / "chrome"
    try:
        with (c_dir / "blm_panel.css").open(encoding="utf-8", errors="replace") as f:
            m = _DDBLM_VERSION_RE.match(f.readline())
    except OSError:
        return None
    if not m:
        return None
    try:
        code = _code_stamp((c_dir / DDBLM_CODE).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        code = None
    return _newest_tag(m[1], code)


def installed_ddblm(profile_dirs: list[Path], recorded: str | None) -> str | None:
    """The oldest version among the profiles (an update is due while one is
    behind); `recorded` if a profile's CSS has no stamp."""
    found = [profile_ddblm(p) for p in profile_dirs]
    if not found or None in found:
        return recorded
    return min(found)


def ddblm_display(tag: str | None) -> str:
    """"ddblm-20261015123456" -> "2026-10-15 12:34", like the themes."""
    m = re.fullmatch(r"ddblm-(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})\d*", tag or "")
    return f"{m[1]}-{m[2]}-{m[3]} {m[4]}:{m[5]}" if m else (tag or "–")


def _ddblm_fetch(rel: str, out: Path, local_dir: str | None, ref: str = DDBLM_BRANCH) -> bool:
    if local_dir:
        src = Path(local_dir) / rel
        if src.is_file():
            shutil.copy2(src, out)
            return True
    try:
        with net.urlopen(net.request(f"{DDBLM_RAW}/{ref}/{rel}")) as resp:
            out.write_bytes(resp.read())
        return True
    except (urllib.error.URLError, OSError):
        return False


_ICON_URL_RE = re.compile(r'url\("panel-icons/([^"]+)\.svg"\)')


def apply_bookmarklets(profile_dir: Path, local_dir: str | None = None, current: str | None = None,
                       release: DdblmRelease | None = None, force: bool = False) -> str | None:
    """ddblm's CSS and icons into the profile's chrome/. Returns the ddblm
    version now there (to record; `current` when nothing new got in).

    From `release` (default: the latest), skipped unless `force` when that
    is `current` or already in the CSS; all files from that one commit. If
    GitHub can't be asked, from master, unrecorded. Unreachable ddblm is a warning for
    the caller, never a hard failure. MYFOX_DDBLM_LOCAL (a checkout, dev
    use) records nothing."""
    c_dir = profile_dir / "chrome"
    c_dir.mkdir(parents=True, exist_ok=True)
    css = c_dir / "blm_panel.css"
    src_dir = Path(local_dir) if local_dir and (Path(local_dir) / "icons").is_dir() else None

    ref, tag = DDBLM_BRANCH, None
    if not local_dir:
        try:
            release = release or latest_ddblm_release()
        except OSError:
            release = None
        if release:
            if not force and release.tag in (current, profile_ddblm(profile_dir)) and css.is_file():
                return release.tag
            ref, tag = release.sha, release.tag

    if not _ddblm_fetch("docs/blm_panel.css", css, local_dir, ref):
        return current
    # Best-effort, like an icon: a ddblm from before it has none.
    _ddblm_fetch(f"docs/{DDBLM_CODE}", c_dir / DDBLM_CODE, local_dir, ref)

    icons_dir = c_dir / "panel-icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    if src_dir:
        for f in sorted(src_dir.glob("icons/*.svg")):
            shutil.copy2(f, icons_dir / f.name)
    else:
        names: set[str] = set()
        for css_file in (css, c_dir / "userChrome.css"):
            if css_file.is_file():
                names.update(_ICON_URL_RE.findall(css_file.read_text(encoding="utf-8")))
        names.add("import-bookmarklets")
        for name in sorted(names):
            # Best-effort per icon: a missing icon is no reason to abort.
            _ddblm_fetch(f"icons/{name}.svg", icons_dir / f"{name}.svg", local_dir, ref)

    return None if local_dir else (tag or current)


def tweak_profile(profile_dir: Path, state) -> None:
    """Everything the tweaks put into one profile, with the choices the
    install saved in `state`."""
    from . import addons

    apply_chrome(profile_dir)
    apply_theme_pref(profile_dir, profile_theme(profile_dir) or state.get("theme", "dark"))
    if state.get("doh") is False:
        apply_doh_off(profile_dir)
    # Downloaded only if there's a newer release or a theme is missing.
    themes, _missing = addons.fetch_themes(profile_dir, local_dir=os.environ.get("MYFOX_TWEAKS_LOCAL"),
                                           current=state.get("themes_version"))
    state.set("themes_version", themes)
    if state.get("opt_plasma") and addons.is_plasma_session():
        addons.apply_amo_addons(profile_dir, [addons.MYFOX_ADDON_PLASMA])
    if state.get("opt_bl", True):
        # Downloaded only if ddblm changed or the CSS is missing.
        state.set("ddblm_version", apply_bookmarklets(profile_dir, local_dir=os.environ.get("MYFOX_DDBLM_LOCAL"),
                                                      current=state.get("ddblm_version")))


def reapply_tweaks(install_dir: Path, profile_dirs: list[Path], state) -> None:
    """Applies the tweaks in paths.tweaks_dir() again (after reinstall or a
    tweaks update) to the install and every MyFox profile."""
    apply_autoconfig(install_dir)
    for profile_dir in profile_dirs:
        tweak_profile(profile_dir, state)
