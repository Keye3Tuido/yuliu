"""Read-only checks for a synchronized three-platform release (Python 3.11+)."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import tomllib
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPO = "Keye3Tuido/yuliu"


def versions(root, tag, code):
    if not re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", tag) or not re.fullmatch(r"[1-9][0-9]*", code):
        raise ValueError("Expected vX.Y.Z and positive Android versionCode")
    version = tag[1:]
    package = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    android = ET.parse(root / "android/app/src/main/AndroidManifest.xml").getroot()
    ns = "{http://schemas.android.com/apk/res/android}"
    if android.get(ns + "versionCode") != code:
        raise ValueError("Android versionCode mismatch")
    tree = ast.parse((root / "src/yuliu/__init__.py").read_text(encoding="utf-8"))
    desktop = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
               and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)}
    for source, actual in (("package", package["project"]["version"]), ("Android", android.get(ns + "versionName")),
                           ("Windows", desktop.get("WINDOWS_VERSION")), ("macOS", desktop.get("MACOS_VERSION"))):
        if actual != version:
            raise ValueError(f"{source}: expected {version}, found {actual}")
    notes = root / "docs/releases" / f"{tag}.md"
    if not notes.is_file() or not notes.read_text(encoding="utf-8").startswith(f"## 语流 {tag}\n"):
        raise ValueError(f"Missing or incorrect release notes: {notes}")


def api(endpoint):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{endpoint}"], timeout=45))


def release_for(tag):
    # The public releases/tags endpoint does not expose unpublished drafts.
    page = 1
    while True:
        rows = api(f"releases?per_page=100&page={page}")
        for row in rows:
            if row["tag_name"] == tag:
                return row
        if len(rows) < 100:
            return None
        page += 1


def available(tag):
    if release_for(tag) or any(r["ref"] == f"refs/tags/{tag}" for r in api(f"git/matching-refs/tags/{tag}")):
        raise ValueError(f"{tag} already exists; inspect the release or draft before proceeding")


def local_mac_asset(tag, sha, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid local Mac digest or source")
    draft = release_for(tag)
    if (not draft or not draft["draft"] or draft["prerelease"] or draft["target_commitish"] != sha
            or len(draft["assets"]) != 1 or any(r["ref"] == f"refs/tags/{tag}"
                                               for r in api(f"git/matching-refs/tags/{tag}"))):
        raise ValueError("Expected an untagged, Mac-only draft for this commit")
    asset = draft["assets"][0]
    if (asset["name"] != "Yuliu-macOS-arm64.zip" or asset["state"] != "uploaded"
            or asset["digest"] != "sha256:" + digest or not 0 < asset["size"] <= 1536 * 1024**2):
        raise ValueError("Unexpected local Mac asset")
    return int(asset["id"])


def verify_draft(tag, sha, folder):
    # A per-platform batch tag differs from the unchanged Android version.
    inventory = json.loads((folder / "platform-versions.json").read_text(encoding="utf-8"))
    android = [p.get("name") for p in inventory.get("platforms", []) if p.get("platform") == "android"]
    if len(android) != 1 or not isinstance(android[0], str) or not android[0].startswith("Yuliu-Android-v"):
        raise ValueError("Expected exactly one Android asset name in the release inventory")
    names = {"Yuliu-Windows-x64.exe", "Yuliu-macOS-arm64.zip", android[0],
             "platform-versions.json", "SHA256SUMS.txt"}
    expected = {}
    for name in names:
        path = folder / name
        with path.open("rb") as stream:
            expected[name] = (path.stat().st_size, "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest())
    # Retry only reads while GitHub populates the draft and asset digests.
    for delay in (0, 2, 5, 10, 20):
        time.sleep(delay)
        try:
            draft = release_for(tag)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if delay == 20:
                raise
            continue
        if draft is None:
            continue
        if not draft["draft"] or draft["target_commitish"] != sha:
            raise ValueError("Unexpected draft state or source commit")
        assets = draft["assets"]
        if len(assets) != len(names) or {a["name"] for a in assets} != names:
            continue
        if any(a["state"] != "uploaded" or not a.get("digest") for a in assets):
            continue
        for a in assets:
            if (a["size"], a["digest"]) != expected[a["name"]]:
                raise ValueError(f"Asset verification failed: {a['name']}")
        print("Verified five draft assets:", draft["html_url"])
        return
    raise ValueError("Draft or digest not visible yet; inspect the existing draft, do not upload again")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", nargs="?")
    parser.add_argument("code", nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--remote", action="store_true")
    mode.add_argument("--verify-draft", metavar="SOURCE_SHA")
    args = parser.parse_args()
    if args.tag is None and args.code is None and not (args.remote or args.verify_draft):
        manifest = ET.parse(ROOT / "android/app/src/main/AndroidManifest.xml").getroot()
        ns = "{http://schemas.android.com/apk/res/android}"
        args.tag = "v" + manifest.attrib[ns + "versionName"]
        args.code = manifest.attrib[ns + "versionCode"]
    if not args.tag or not args.code:
        parser.error("provide both tag and Android versionCode")
    versions(ROOT, args.tag, args.code)
    if args.remote:
        available(args.tag)
    if args.verify_draft:
        verify_draft(args.tag, args.verify_draft, Path("release"))
    print("Release checks passed:", args.tag, args.code)
