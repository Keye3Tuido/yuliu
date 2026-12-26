"""Build a self-contained arm64 APK with the SDK CLI. No Gradle downloads."""
import hashlib, importlib.metadata, os, platform, shutil, subprocess, sys, tarfile, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "android/app/src/main"
OUT = ROOT / "build/yuliu-android"
DEPS = OUT / "deps"
VERSION = "2.0.4"
RUNTIME_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.4/sherpa-onnx-v2.0.4-android.tar.bz2"
RUNTIME_SHA = "f173fd0253aba5a2258816a72dc2789e34f9a7ac27d29994e347adb9bdfe7305"
HEADER_SHA = "584fab7e0a2e5efc2655fcf181f5949bf2fb506fbec0994c042cdf57b3ed277b"
MODEL_NAME = "x-asr-480ms-zh-en-punct"
MODEL = Path(os.getenv("YULIU_ASR_DIR", Path.home() / "Library/Application Support/Yuliu/models/asr" / MODEL_NAME))
SDK = Path(os.getenv("ANDROID_HOME", Path.home() / "Library/Android/sdk"))
NDK = Path(os.getenv("ANDROID_NDK_HOME", SDK / "ndk/27.2.12479018"))
PLATFORM = SDK / "platforms/android-35/android.jar"
BT = SDK / "build-tools/35.0.0"
HOST = "darwin-x86_64" if sys.platform == "darwin" else "linux-x86_64"
LLVM = NDK / "toolchains/llvm/prebuilt" / HOST / "bin"
ARM = "arm64-v8a"
MODEL_FILES = (
    "encoder.int8.onnx",
    "tokens.txt",
    "decoder.onnx",
    "joiner.int8.onnx",
)

def run(*args, cwd=ROOT):
    subprocess.run([str(a) for a in args], cwd=cwd, check=True)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def runtime(lib):
    archive = DEPS / "runtime.tar.bz2"
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=DEPS) as tmp:
            pending = Path(tmp) / "runtime"
            run("curl", "-fLsS", "--proto", "=https", "--proto-redir", "=https",
                "--connect-timeout", "25", "--max-time", "300", RUNTIME_URL, "-o", pending)
            if digest(pending) != RUNTIME_SHA:
                raise ValueError("Official Android runtime hash mismatch")
            pending.rename(archive)
    if digest(archive) != RUNTIME_SHA:
        raise ValueError("Wrong cached Android runtime: " + str(archive))
    with tarfile.open(archive) as tar:
        for name in ("libonnxruntime.so", "libsherpa-onnx-c-api.so"):
            members = [m for m in tar if m.isfile() and m.name.endswith("/" + ARM + "/" + name)]
            if len(members) != 1:
                raise ValueError("Missing or duplicate library: " + name)
            with tar.extractfile(members[0]) as src, (lib / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)


def native(lib):
    runtime(lib)
    dist = importlib.metadata.distribution("sherpa-onnx")
    include = Path(dist.locate_file("sherpa_onnx/include"))
    if dist.version != VERSION or digest(include / "sherpa-onnx/c-api/c-api.h") != HEADER_SHA:
        raise ValueError("Install matching sherpa-onnx==" + VERSION + " into the build venv")
    run(LLVM / "aarch64-linux-android29-clang", "-O2", "-fPIC", "-shared",
        SRC / "cpp/recognizer.c", "-I", include, "-L", lib, "-lsherpa-onnx-c-api",
        "-Wl,-z,max-page-size=16384", "-Wl,--no-undefined", "-o", lib / "librecognizer.so")


def model_assets(work):
    # Reuse the desktop checksums without importing the desktop GUI or model downloader.
    sys.path.insert(0, str(ROOT / "src"))
    from yuliu.models import ASR_MODEL
    wanted = {Path(m.path).name: m.sha256 for m in ASR_MODEL.files}
    if set(wanted) != set(MODEL_FILES):
        raise ValueError("The bundled model must match the native transducer config")
    lines = []
    for name in MODEL_FILES:
        if digest(MODEL / name) != wanted[name]:
            raise ValueError(f"Invalid model: {name}")
        lines.append(f"{wanted[name]} {name}")
    (work / "model.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")


def package(work, ks, password):
    compiled, dex, lib = work / "classes", work / "dex", work / "lib" / ARM
    for d in (compiled, dex, lib):
        d.mkdir(parents=True)
    native(lib)
    model_assets(work)
    run("javac", "-encoding", "UTF-8", "--release", "11", "-cp", PLATFORM, "-d", compiled,
        *sorted((SRC / "java").rglob("*.java")))
    run(BT / "d8", "--lib", PLATFORM, "--min-api", "29", "--output", dex, *sorted(compiled.rglob("*.class")))
    run(BT / "aapt2", "compile", "--dir", SRC / "res", "-o", work / "res.zip")
    raw = work / "unsigned.apk"
    run(BT / "aapt2", "link", "--manifest", SRC / "AndroidManifest.xml", "-I", PLATFORM,
        "-o", raw, work / "res.zip")
    with zipfile.ZipFile(raw, "a", compression=zipfile.ZIP_STORED) as apk:
        apk.write(dex / "classes.dex", "classes.dex")
        for so in sorted(lib.glob("*.so")):
            apk.write(so, str(so.relative_to(work)))
        for name in MODEL_FILES:
            apk.write(MODEL / name, "assets/" + name)
        apk.write(work / "model.sha256", "assets/model.sha256")
    run(BT / "zipalign", "-P", "16", "-f", "4", raw, work / "aligned.apk")
    signed = work / "Yuliu.apk"
    run(BT / "apksigner", "sign", "--ks", ks, "--ks-pass", "env:" + password,
        "--out", signed, work / "aligned.apk")
    run(BT / "apksigner", "verify", "--verbose", signed)
    run(BT / "zipalign", "-c", "-P", "16", "4", signed)
    run(BT / "aapt", "dump", "permissions", signed)
    target = OUT / "Yuliu-Android-arm64.apk"
    signed.replace(target)
    print(str(target), target.stat().st_size, digest(target), flush=True)


if __name__ == "__main__":
    DEPS.mkdir(parents=True, exist_ok=True)
    if "JAVA_HOME" not in os.environ and sys.platform == "darwin":
        os.environ["JAVA_HOME"] = "/Applications/Android Studio.app/Contents/jbr/Contents/Home"
    if "JAVA_HOME" in os.environ:
        os.environ["PATH"] = os.environ["JAVA_HOME"] + "/bin:" + os.environ["PATH"]
    keystore = Path(os.environ.get("YULIU_KEYSTORE", OUT / "local-debug.jks")).absolute()
    if "YULIU_KEYSTORE" not in os.environ:
        os.environ["YULIU_STOREPASS"] = "android"
        if not keystore.exists():
            run("keytool", "-genkeypair", "-alias", "localdev", "-keyalg", "RSA", "-keysize", "2048",
                "-validity", "3650", "-dname", "CN=Yuliu Local Development", "-keystore", keystore,
                "-storepass:env", "YULIU_STOREPASS", "-keypass:env", "YULIU_STOREPASS")
            keystore.chmod(0o600)
    elif not keystore.is_file() or not os.environ.get("YULIU_STOREPASS"):
        raise ValueError("Custom signing needs a private keystore and YULIU_STOREPASS")
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        package(Path(work), keystore, "YULIU_STOREPASS")
