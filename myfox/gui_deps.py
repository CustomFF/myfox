"""dearpygui for the GUI views. It's a compiled wheel per Python version x
architecture, not portable source, so it isn't in git: the install puts
the matching one next to MyFox's own copy (share_dir()/dearpygui), from
this project's own GitHub release – never PyPI/pip at runtime.

The binary inside is a bare _dearpygui.so – no Python version in its
name, so a newer Python would try to load an old one and may crash rather
than fail to import. Hence the marker file naming the wheel it came from:
ensure_current() compares it with the running Python before any import.

MYFOX_DEARPYGUI_DIR=<dir with the wheels> replaces the release (dev use).
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from . import firefox, net, paths

# A new dearpygui-<VERSION> release is published by hand with --latest=false:
# releases/latest must stay the newest core-*, whose changelog.json about:myfox reads.
VERSION = "2.3.1"
RELEASE_URL = f"https://github.com/CustomFF/myfox/releases/download/dearpygui-{VERSION}"

# The unchanged PyPI wheels the release carries; sha256 from PyPI.
_SHA256 = {
    "cp38-cp38-manylinux1_x86_64": "cd7d63969fb174388bc8c99357fc71c796a8b799d53c03009c0d107fdbccdcad",
    "cp39-cp39-manylinux1_x86_64": "fc965058229e5c5fd448bce1e3f749174fc7c68c0616bef5d06f5d30a7689ec6",
    "cp310-cp310-manylinux1_x86_64": "55ce713722583f1c874bfdb458cc3c0c09200c200419a31128534f7a86f9ccff",
    "cp311-cp311-manylinux1_x86_64": "686423b4f8a30aaf57f1044ec4e3b087beb9cc9b25be812cf92f4e7feff44fd6",
    "cp312-cp312-manylinux1_x86_64": "364b5b6a0953999fec764d529d9bb0b2cc6ab6ed06188e0ded28237c1475ca98",
    "cp313-cp313-manylinux1_x86_64": "e3f64c8d4cae68a3b5be1b7531d08400ccbf1e4ff03c7acfc85954f98993f864",
    "cp314-cp314-manylinux1_x86_64": "953442c7272e57f3686e393edc5cf6ce73cc2f47142739735dfabed403e33770",
    "cp38-cp38-manylinux2014_aarch64": "10e6de05dd1441ad8200ff686ad204700dfb931f4fa00e6b58b49641f0d69a26",
    "cp39-cp39-manylinux2014_aarch64": "21bbdde9c77ee4472e47aea351e649b724bac599eb041515f10c8cd583dbc4ab",
    "cp310-cp310-manylinux2014_aarch64": "853e912c6d1d555711c002f0e1b7d3355b118fe56a42dda92b30e0dbd6528b76",
    "cp311-cp311-manylinux2014_aarch64": "0259a2db7b6c82459ac1402b0d42388a7cd180cd97d7dcb31a5210725c3171d3",
    "cp312-cp312-manylinux2014_aarch64": "199dffebda245c9f59aa7c10c3b7f62963237c5f744150ad9be409b27a2661d3",
    "cp313-cp313-manylinux2014_aarch64": "0d8b7a5a04cd4a6e25dbf162aa0405cf12143a1c82b33e371c20e5ba8d9349f3",
    "cp314-cp314-manylinux2014_aarch64": "43a561b5dc589944a3a2b469e5e68f1ab35ae38b3dcdf1f813ed9d6e024153f8",
    # Windows: only the Python get.ps1 installs; PyPI has no arm64 one.
    "cp314-cp314-win_amd64": "272cc52c66bc5a4a332f13a3af5e603070d47ca7cc4976e6a8c247594e2b3dd0",
}
# Windows: the C++ runtime the wheel's module needs and a fresh Windows
# lacks (Microsoft's, from Firefox's own install, which carries it too);
# beside the module, as the wheel carries its vcruntime140_1.dll.
RUNTIME = "msvcp140.dll"
RUNTIME_SHA256 = "7c26614e1d733892c2deac7e245ce115504b1d80592dd0a01b08e3e5a55f89ca"
_PLATFORM = ({"amd64": "win_amd64"} if os.name == "nt"
             else {"amd64": "manylinux1_x86_64", "arm64": "manylinux2014_aarch64"})
MARKER = ".myfox-wheel"


def wheel_name(version_info=sys.version_info, arch: str | None = None) -> str | None:
    """The wheel for this Python and architecture, None if there is none."""
    platform = _PLATFORM.get(arch or firefox.detect_arch() or "")
    py = f"cp{version_info[0]}{version_info[1]}"
    tag = f"{py}-{py}-{platform}"
    return f"dearpygui-{VERSION}-{tag}.whl" if tag in _SHA256 else None


def _current_tag() -> str | None:
    name = wheel_name()
    return name[len(f"dearpygui-{VERSION}-"):-len(".whl")] if name else None


def ensure_current(target: Path) -> None:
    """Before importing: if target/dearpygui wasn't made for this Python
    (e.g. the distro upgraded it after the install), fetch the right one."""
    marker = target / "dearpygui" / MARKER
    installed = marker.read_text(encoding="utf-8").strip() if marker.is_file() else None
    if installed is None or installed != _current_tag():
        install_into(target, reuse_importable=False)


def install_into(target: Path, reuse_importable: bool = True) -> None:
    """Puts the dearpygui package at target/dearpygui. One that is already
    importable here (bootstrap fetched it for a --gui install, or a dev
    setup) is copied unless reuse_importable is off; otherwise the wheel is
    fetched and checked. Raises OSError/RuntimeError on failure."""
    dest = target / "dearpygui"
    spec = importlib.util.find_spec("dearpygui") if reuse_importable else None
    if spec and spec.submodule_search_locations:
        source = Path(next(iter(spec.submodule_search_locations)))
        if source.resolve() != dest.resolve():
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__"))
        # Importable by this very Python, so it's this Python's wheel.
        (dest / MARKER).write_text(f"{_current_tag()}\n", encoding="utf-8")
        return

    name = wheel_name()
    if name is None:
        raise RuntimeError(f"no dearpygui {VERSION} wheel for Python {sys.version_info[0]}.{sys.version_info[1]} "
                           f"on {firefox.detect_arch() or 'this architecture'}")
    tag = name[len(f"dearpygui-{VERSION}-"):-len(".whl")]
    data = _fetch(name, _SHA256[tag])
    runtime = _fetch(RUNTIME, RUNTIME_SHA256) if paths.WINDOWS else None

    with tempfile.TemporaryDirectory() as tmp:
        wheel = Path(tmp) / name
        wheel.write_bytes(data)
        with zipfile.ZipFile(wheel) as zf:
            members = [m for m in zf.namelist() if m.startswith("dearpygui/")]
            zf.extractall(tmp, members)
        if runtime is not None:
            (Path(tmp) / "dearpygui" / RUNTIME).write_bytes(runtime)
        shutil.rmtree(dest, ignore_errors=True)
        shutil.move(str(Path(tmp) / "dearpygui"), str(dest))
    (dest / MARKER).write_text(f"{tag}\n", encoding="utf-8")


def _fetch(name: str, sha256: str) -> bytes:
    """A file of the release (or of MYFOX_DEARPYGUI_DIR), checked."""
    local = os.environ.get("MYFOX_DEARPYGUI_DIR")
    if local:
        data = (Path(local) / name).read_bytes()
    else:
        with net.urlopen(net.request(f"{RELEASE_URL}/{name}")) as resp:
            data = resp.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError(f"{name}: checksum mismatch")
    return data


# A tiny off-screen window and one frame. Run in a child process: where
# Mesa sees the GPU but can't open it, creating the window hangs inside
# dearpygui for good (holding the GIL), which only a timeout can catch.
_PROBE = (
    "import dearpygui.dearpygui as d; d.create_context(); "
    "d.create_viewport(title='MyFox', width=1, height=1, x_pos=-100, y_pos=-100, decorated=False); "
    "d.setup_dearpygui(); d.show_viewport(); d.render_dearpygui_frame(); d.destroy_context()"
)
PROBE_TIMEOUT = 10


def window_works(env_extra: dict | None = None) -> bool:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p), **(env_extra or {}))
    try:
        # -c looks in the current directory first.
        result = subprocess.run([sys.executable, "-c", _PROBE], env=env, cwd=paths.myfox_root(), timeout=PROBE_TIMEOUT,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError):
        return False
    return result.returncode == 0


def prepare() -> None:
    """Call before importing dearpygui. In the installed copy, makes sure its
    dearpygui is the one for this Python (fetching it if not); a working
    copy is left to whatever is on sys.path. Then checks a window can
    actually open, falling back to Mesa's software rendering; raises
    RuntimeError when neither works."""
    from . import launcher

    share = launcher.share_dir()
    if paths.myfox_root().resolve() == share.resolve():
        ensure_current(share)
    if window_works():
        return
    if window_works({"LIBGL_ALWAYS_SOFTWARE": "1"}):
        os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"  # read when this process opens its window
        return
    raise RuntimeError("no window could be opened" + ("" if paths.WINDOWS else " (OpenGL)"))
