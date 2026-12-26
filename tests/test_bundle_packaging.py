"""Exercise the exact data mappings consumed by all desktop specs without large downloads."""
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from PyInstaller.archive.writers import CArchiveWriter

with pytest.MonkeyPatch.context() as patch:
    patch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import bundle_models as bundle


@pytest.fixture
def assets(tmp_path, monkeypatch):
    monkeypatch.setenv("YULIU_MODELS_DIR", str(tmp_path))
    monkeypatch.delenv("YULIU_SENSEVOICE_DIR", raising=False)
    monkeypatch.setattr(bundle.models, "fetch_file", lambda *a: pytest.fail("unexpected download"))
    monkeypatch.setattr(bundle.models, "install_sensevoice", lambda *a: pytest.fail("unexpected download"))

    def tiny(path):
        data = path.encode()
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return bundle.models.ModelFile(path, len(data), hashlib.sha256(data).hexdigest(), ("mirror", "official"))

    files = []
    for name in ("ASR_MODEL", "LLM_MODEL", "SENSE_MODEL"):
        items = tuple(tiny(item.path) for item in getattr(bundle.models, name).files)
        monkeypatch.setattr(bundle.models, name, SimpleNamespace(files=items))
        files.extend(items)
    runtime = tiny("runtime/llama.zip")
    monkeypatch.setattr(bundle, "runtime_spec", lambda: SimpleNamespace(archive=runtime))
    return [*files, runtime]


def test_offline_layout(assets, tmp_path, monkeypatch):
    supplied = tmp_path / "original"
    supplied.mkdir()
    for item in bundle.models.SENSE_MODEL.files:
        (tmp_path / item.path).rename(supplied / item.name)
    monkeypatch.setenv("YULIU_SENSEVOICE_DIR", str(supplied))
    destinations = {Path(folder) / Path(src).name: Path(src) for src, folder in bundle.model_datas()}
    assert len(assets) == 8
    for asset in assets:
        assert destinations[Path("bundled-models") / asset.path].read_bytes() == asset.path.encode()
    for name in bundle.LICENSE_FILES:
        assert destinations[Path("bundled-models/licenses") / name] == bundle.LICENSES / name


def test_reject_missing_corrupt_or_unsupported(assets, tmp_path, monkeypatch):
    for item in assets:
        path = tmp_path / item.path
        path.write_bytes(bytes(item.size))
        with pytest.raises(ValueError, match="SHA-256"):
            bundle.model_datas()
        path.unlink()
        with pytest.raises(ValueError, match="Missing"):
            bundle.model_datas()
        path.write_bytes(item.path.encode())
    monkeypatch.setattr(bundle, "LICENSES", tmp_path)
    with pytest.raises(ValueError, match="license"):
        bundle.model_datas()
    monkeypatch.setattr(bundle, "runtime_spec", lambda: None)
    with pytest.raises(RuntimeError, match="runtime"):
        bundle.model_datas()


def test_explicit_download(assets, tmp_path, monkeypatch):
    requests = []
    sense = []
    monkeypatch.setattr(bundle.models, "fetch_file", lambda item, root: requests.append((item.path, item.urls[0], root)))
    monkeypatch.setattr(bundle.models, "install_sensevoice", sense.append)
    list(bundle.payload(download=True))
    assert sense == [tmp_path]
    assert requests == [(item.path, "official", tmp_path) for item in assets if item not in bundle.models.SENSE_MODEL.files]


def test_check_portable_archive(assets, tmp_path, monkeypatch):
    exe = tmp_path / "test.exe"
    entries = [(str(Path(folder) / Path(src).name), src, True, "x") for src, folder in bundle.model_datas()]
    CArchiveWriter(str(exe), entries, "python.dll")
    monkeypatch.setattr(sys, "argv", ["bundle_models.py", "--verify", str(exe)])
    bundle.main()
    target, _, compress, kind = entries[0]
    entries[0] = (target, entries[1][1], compress, kind)
    CArchiveWriter(str(exe), entries, "python.dll")
    with pytest.raises(ValueError, match="packaged SHA-256"):
        bundle.main()


@pytest.mark.skipif(sys.platform == "win32", reason="macOS bundle symlinks")
def test_check_app_resources(assets, tmp_path, monkeypatch):
    app = tmp_path / "test.app"
    contents = app / "Contents"
    for src, folder in bundle.model_datas():
        dest = contents / "Resources" / folder / Path(src).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(Path(src).read_bytes())
    link = contents / "Frameworks/bundled-models"
    link.parent.mkdir()
    link.symlink_to("../Resources/bundled-models")
    # Verify the shipped package even on a host with an empty model cache.
    monkeypatch.setenv("YULIU_MODELS_DIR", str(tmp_path / "empty"))
    monkeypatch.setattr(sys, "argv", ["bundle_models.py", "--verify", str(app)])
    bundle.main()
    link.unlink()
    with pytest.raises(FileNotFoundError):
        bundle.main()
