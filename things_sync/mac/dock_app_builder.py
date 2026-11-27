"""Builds the Things Sync Dock app and keeps a single icon for it in the Dock."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

SOURCE_DIR: Path = Path(__file__).resolve().parent
APP_NAME: str = "Things Sync.app"
BUNDLE_ID: str = "com.things3googlesync.app"
ICON_SIZES: List[int] = [16, 32, 128, 256, 512]


def buildDockApp(repo_root: Path, applications_dir: Optional[Path] = None) -> Path:
    """Compile the app into the user's Applications folder and add it to the Dock."""
    destination_dir: Path = applications_dir or (Path.home() / "Applications")
    destination_dir.mkdir(parents=True, exist_ok=True)
    python_path: Path = repo_root / "venv" / "bin" / "python"
    if not python_path.is_file():
        raise SystemExit("No Python environment at " + str(python_path) + ". Create the venv first.")
    icon_source: Path = SOURCE_DIR / "AppIcon.jpg"
    if not icon_source.is_file():
        raise SystemExit("The app icon is missing at " + str(icon_source) + ".")
    app_path: Path = destination_dir / APP_NAME
    quitRunningApp()
    if app_path.exists():
        shutil.rmtree(app_path)
    mac_dir: Path = app_path / "Contents" / "MacOS"
    resource_dir: Path = app_path / "Contents" / "Resources"
    mac_dir.mkdir(parents=True)
    resource_dir.mkdir(parents=True)
    shutil.copy(SOURCE_DIR / "Info.plist", app_path / "Contents" / "Info.plist")
    writeLaunchFile(resource_dir / "launch.json", python_path, repo_root)
    compileLauncher(SOURCE_DIR / "launcher.swift", mac_dir / "Things Sync")
    buildIcon(icon_source, resource_dir / "AppIcon.icns")
    signApp(app_path)
    addToDock(app_path)
    return app_path


def writeLaunchFile(target_path: Path, python_path: Path, repo_root: Path) -> None:
    payload: Dict[str, str] = {"python": str(python_path), "workdir": str(repo_root)}
    target_path.write_text(json.dumps(payload), encoding="utf-8")


def compileLauncher(source_path: Path, executable_path: Path) -> None:
    result: "subprocess.CompletedProcess[str]" = subprocess.run(
        ["swiftc", "-O", "-framework", "Cocoa", "-o", str(executable_path), str(source_path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "The Dock app failed to compile.")
    executable_path.chmod(0o755)


def buildIcon(source_image: Path, icns_path: Path) -> None:
    iconset_dir: Path = icns_path.parent / "AppIcon.iconset"
    if iconset_dir.exists():
        shutil.rmtree(iconset_dir)
    iconset_dir.mkdir()
    for size in ICON_SIZES:
        renderIcon(source_image, iconset_dir / ("icon_" + str(size) + "x" + str(size) + ".png"), size)
        renderIcon(source_image, iconset_dir / ("icon_" + str(size) + "x" + str(size) + "@2x.png"), size * 2)
    result: "subprocess.CompletedProcess[str]" = subprocess.run(
        ["iconutil", "-c", "icns", str(iconset_dir), "-o", str(icns_path)], capture_output=True, text=True
    )
    shutil.rmtree(iconset_dir)
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "The app icon could not be built.")


def renderIcon(source_image: Path, target_path: Path, size: int) -> None:
    subprocess.run(
        ["sips", "-s", "format", "png", "-z", str(size), str(size), str(source_image), "--out", str(target_path)],
        capture_output=True,
        text=True,
        check=True,
    )


def signApp(app_path: Path) -> None:
    subprocess.run(
        ["codesign", "--force", "--sign", "-", "--identifier", BUNDLE_ID, str(app_path)],
        capture_output=True,
        text=True,
        check=True,
    )


def quitRunningApp() -> None:
    """Stop a copy we built earlier. Matching the exact process name never launches the app."""
    subprocess.run(["pkill", "-x", "Things Sync"], capture_output=True, text=True)


def fileURL(app_path: Path) -> str:
    uri: str = app_path.resolve().as_uri()
    if not uri.endswith("/"):
        uri += "/"
    return uri


def bookmarkData(app_path: Path) -> bytes:
    """The Dock remembers an app by a bookmark, not only by its path."""
    from Foundation import NSURL

    url: Any = NSURL.fileURLWithPath_(str(app_path.resolve()))
    data: Any
    error: Any
    data, error = url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error_(0, None, None, None)
    if data is None:
        raise SystemExit("Could not bookmark the app for the Dock (" + str(error) + ").")
    return bytes(data)


def dockTile(app_path: Path) -> Dict[str, Any]:
    return {
        "GUID": random.randint(1, 2**31 - 1),
        "tile-type": "file-tile",
        "tile-data": {
            "dock-extra": False,
            "file-type": 41,
            "file-label": "Things Sync",
            "bundle-identifier": BUNDLE_ID,
            "file-data": {"_CFURLString": fileURL(app_path), "_CFURLStringType": 15},
            "book": bookmarkData(app_path),
        },
    }


def isOurTile(tile: Dict[str, Any], app_path: Path) -> bool:
    data: Dict[str, Any] = tile.get("tile-data", {})
    if data.get("bundle-identifier") == BUNDLE_ID:
        return True
    location: str = str(data.get("file-data", {}).get("_CFURLString", ""))
    return quote(app_path.name) in location or app_path.name in location


def addToDock(app_path: Path) -> None:
    import CoreFoundation

    current: Any = CoreFoundation.CFPreferencesCopyAppValue("persistent-apps", "com.apple.dock")
    tiles: List[Dict[str, Any]] = [dict(tile) for tile in list(current or [])]
    tiles = [tile for tile in tiles if not isOurTile(tile, app_path)]
    tiles.append(dockTile(app_path))
    CoreFoundation.CFPreferencesSetAppValue("persistent-apps", tiles, "com.apple.dock")
    CoreFoundation.CFPreferencesAppSynchronize("com.apple.dock")
    subprocess.run(["killall", "Dock"], capture_output=True, text=True)
