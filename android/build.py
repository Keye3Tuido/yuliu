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
SENSEVOICE_PACK = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
SENSEVOICE_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{SENSEVOICE_PACK}.tar.bz2"
SENSEVOICE_ARCHIVE = (163002883, "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e")
SENSEVOICE_FILES = {
    "model.int8.onnx": (239233841, "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51"),
    "tokens.txt": (315894, "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc"),
}
MODELS = Path.home() / "Library/Application Support/Yuliu/models"
MODEL = Path(os.getenv("YULIU_ASR_DIR", MODELS / "asr" / MODEL_NAME))
LLM_DIR = Path(os.getenv("YULIU_LLM_DIR", MODELS / "llm"))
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


# Built from the vendored upstream C++ tree in a digest-pinned source distribution.
LLAMA_PIN = "0.3.38"
LLAMA_ARCHIVE = "https://files.pythonhosted.org/packages/6c/50/e3eba8a25c3927659da15d80bdc3f5ce8692f4f7cda16eeabde5185e1164/llama_cpp_python-0.3.38.tar.gz"
LLAMA_SHA = "0570c9736b5e2a239b651da18687238eeba7fc2369dcdfd8cbb009dc1321e23f"


def build_corrector(lib):
    source = DEPS / ("llama-runtime-" + LLAMA_PIN)
    build = OUT / "local-llama-arm"
    archive = source / "upstream.tar.gz"
    source.mkdir(exist_ok=True)
    if not archive.is_file():
        with tempfile.TemporaryDirectory(dir=DEPS) as td:
            pending = Path(td) / "source"
            run("curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--max-time", "300",
                "--retry", "2", LLAMA_ARCHIVE, "-o", pending)
            if digest(pending) != LLAMA_SHA: raise ValueError("Unverified llama.cpp source")
            pending.replace(archive)
    if digest(archive) != LLAMA_SHA: raise ValueError("Invalid llama.cpp source archive")
    # Extract only ordinary files, never links, tools, sample binaries or archive paths outside this tree.
    with tarfile.open(archive) as tar:
        for item in tar:
            if not item.isfile() or "/vendor/llama.cpp/" not in item.name: continue
            name = item.name.split("/vendor/llama.cpp/", 1)[1]
            if name.split("/")[0] not in {"vendor", "CMakeLists.txt", "cmake", "ggml", "include", "src", "LICENSE"}: continue
            if ".." in Path(name).parts or Path(name).is_absolute(): raise ValueError("unsafe source file")
            dest = source / name
            if not dest.resolve().is_relative_to(source.resolve()): raise ValueError("unsafe source destination")
            if dest.is_file() and dest.stat().st_size == item.size and int(dest.stat().st_mtime) == item.mtime: continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(item) as data, dest.open("wb") as handle: shutil.copyfileobj(data, handle)
            os.utime(dest, (item.mtime, item.mtime))
    run("cmake", "-G", "Ninja", "-S", source, "-B", build,
        "-DCMAKE_TOOLCHAIN_FILE=" + str(NDK / "build/cmake/android.toolchain.cmake"),
        "-DANDROID_ABI=" + ARM, "-DANDROID_PLATFORM=android-29", "-DANDROID_STL=c++_static",
        "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DGGML_NATIVE=OFF",
        "-DGGML_OPENMP=OFF",
        "-DGGML_CPU_KLEIDIAI=OFF",
        "-DGGML_LLAMAFILE=OFF",
        "-DGGML_CPU_ARM_ARCH=armv8-a",
        "-DGGML_CPU_ALL_VARIANTS=OFF",
        "-DGGML_BACKEND_DL=OFF",
        "-DGGML_ACCELERATE=OFF",
        "-DGGML_BLAS=OFF",
        "-DGGML_METAL=OFF",
        "-DGGML_VULKAN=OFF",
        "-DLLAMA_CURL=OFF",
        "-DLLAMA_OPENSSL=OFF",
        "-DLLAMA_BUILD_COMMON=OFF",
        "-DLLAMA_BUILD_TESTS=OFF",
        "-DLLAMA_BUILD_EXAMPLES=OFF",
        "-DLLAMA_BUILD_SERVER=OFF",
        "-DLLAMA_BUILD_TOOLS=OFF",
        "-DLLAMA_BUILD_APP=OFF",
        "-DLLAMA_BUILD_WEBUI=OFF",
        "-DGGML_CPU_REPACK=OFF",
        "-DLLAMA_ALL_WARNINGS=OFF",
        "-DGGML_ALL_WARNINGS=OFF",
        "-DCMAKE_CXX_FLAGS=-fvisibility=hidden -ffunction-sections -fdata-sections",
    )
    run("cmake", "--build", build, "--target", "llama", "-j", os.getenv("LLAMA_BUILD_JOBS", "5"))
    run(LLVM / "aarch64-linux-android29-clang++", SRC / "cpp/corrector.cpp",
        "-I", source / "include", "-I", source / "ggml/include",
        "-std=c++17", "-O2", "-fPIC", "-shared", "-fvisibility=hidden",
        "-static-libstdc++", "-Wl,--gc-sections", "-Wl,--exclude-libs,ALL", "-Wl,-z,max-page-size=16384", "-Wl,--no-undefined", "-Wl,--start-group",
        build / "src/libllama.a",
        build / "ggml/src/libggml.a",
        build / "ggml/src/libggml-cpu.a",
        build / "ggml/src/libggml-base.a",
        "-Wl,--end-group", "-lm", "-ldl", "-llog", "-landroid", "-latomic", "-s", "-o", lib / "libcorrector.so")
    return source / "LICENSE"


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
    if os.environ.get("YULIU_SHERPA_INCLUDE"):
        include = Path(os.environ["YULIU_SHERPA_INCLUDE"])
    else:
        dist = importlib.metadata.distribution("sherpa-onnx")
        include = Path(dist.locate_file("sherpa_onnx/include"))
        if dist.version != VERSION:
            raise ValueError("Install matching sherpa-onnx==" + VERSION + " into the build venv")
    if digest(include / "sherpa-onnx/c-api/c-api.h") != HEADER_SHA:
        raise ValueError("Wrong sherpa-onnx C header for version " + VERSION)
    run(LLVM / "aarch64-linux-android29-clang", "-O2", "-fPIC", "-shared",
        SRC / "cpp/recognizer.c", "-I", include, "-L", lib, "-lsherpa-onnx-c-api",
        "-Wl,-z,max-page-size=16384", "-Wl,--no-undefined", "-o", lib / "librecognizer.so")


def verify_model(path, size, sha256):
    if not path.is_file() or path.stat().st_size != size or digest(path) != sha256:
        raise ValueError(f"Missing or invalid model (size/SHA-256): {path}")


def sensevoice_assets(work):
    supplied = os.getenv("YULIU_SENSEVOICE_DIR")
    directory = Path(supplied) if supplied else work / "sensevoice"
    if not supplied:
        archive = DEPS / (SENSEVOICE_PACK + ".tar.bz2")
        if not archive.exists():
            pending = work / "sensevoice.tar.bz2"
            run("curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                "--connect-timeout", "25", "--max-time", "600", "--retry", "2",
                "--max-filesize", SENSEVOICE_ARCHIVE[0], SENSEVOICE_URL, "-o", pending)
            verify_model(pending, *SENSEVOICE_ARCHIVE)
            pending.replace(archive)
        else:
            verify_model(archive, *SENSEVOICE_ARCHIVE)
        directory.mkdir()
        # Only stream the two pinned regular files into fresh, fixed destinations.
        members = {f"{SENSEVOICE_PACK}/{name}": name for name in SENSEVOICE_FILES}
        with tarfile.open(archive, "r|bz2") as tar:
            for entry in tar:
                name = members.get(entry.name)
                if name is None:
                    continue
                if not entry.isfile() or entry.size != SENSEVOICE_FILES[name][0]:
                    raise ValueError(f"Invalid SenseVoice archive member: {name}")
                with tar.extractfile(entry) as src, (directory / name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    files = []
    for name, spec in SENSEVOICE_FILES.items():
        verify_model(directory / name, *spec)
        files.append(directory / name)
    return files


def bundle_sensevoice(apk, files):
    for path in files:
        apk.write(path, "assets/sensevoice/" + path.name, compress_type=zipfile.ZIP_DEFLATED)
    manifest = "".join(f"{sha} {name}\n" for name, (_, sha) in SENSEVOICE_FILES.items())
    apk.writestr("assets/sensevoice/model.sha256", manifest, compress_type=zipfile.ZIP_DEFLATED)


def model_assets(work):
    # Reuse the desktop checksums without importing the desktop GUI or model downloader.
    sys.path.insert(0, str(ROOT / "src"))
    from yuliu.models import ASR_MODEL, LLM_MODEL
    import json
    data = {"speech": ASR_MODEL, "fix": LLM_MODEL}
    payload = {key: {"title": model.title, "files": [
        {"name": Path(m.path).name, "size": m.size, "sha256": m.sha256, "urls": list(m.urls)}
        for m in model.files]} for key, model in data.items()}
    (work / "models.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    wanted = {Path(m.path).name: m.sha256 for m in ASR_MODEL.files}
    if set(wanted) != set(MODEL_FILES):
        raise ValueError("The bundled model must match the native transducer config")
    if len(LLM_MODEL.files) != 1 or not LLM_MODEL.files[0].name.endswith(".gguf"):
        raise ValueError("The bundled corrector requires a single GGUF")
    weights = []
    for directory, spec in ((MODEL, ASR_MODEL), (LLM_DIR, LLM_MODEL)):
        for asset in spec.files:
            path = directory / asset.name
            verify_model(path, asset.size, asset.sha256)
            weights.append(path)
    # The recognizer consumes this legacy ASR-only manifest in its original order.
    lines = [f"{wanted[name]} {name}" for name in MODEL_FILES]
    (work / "model.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return weights


def distribution_notices():
    """Preserve the relative license links from the standalone distribution."""
    base = ROOT / "android"
    yield base / "THIRD-PARTY.md", "assets/THIRD-PARTY.md"
    licenses = base / "licenses"
    for name in ("models-Apache-2.0.txt", "models-NOTICE.txt", "SenseVoice-MODEL_LICENSE.md"):
        yield licenses / name, "assets/licenses/" + name
    upstream = sorted((licenses / "upstream").glob("*.txt"))
    if not upstream:
        raise ValueError("Missing upstream licenses")
    for source in upstream:
        yield source, "assets/licenses/" + source.name


def package(work, ks, password):
    compiled, dex, lib = work / "classes", work / "dex", work / "lib" / ARM
    for d in (compiled, dex, lib):
        d.mkdir(parents=True)
    weights = model_assets(work)
    sensevoice = sensevoice_assets(work)
    native(lib)
    license_file = build_corrector(lib)
    run("javac", "-encoding", "UTF-8", "--release", "11", "-cp", PLATFORM, "-d", compiled,
        *sorted((SRC / "java").rglob("*.java")))
    run(BT / "d8", "--lib", PLATFORM, "--min-api", "29", "--output", dex, *sorted(compiled.rglob("*.class")))
    # Launcher, home and floating icon all use the same desktop asset.
    res = shutil.copytree(SRC / "res", work / "res")
    (res / "drawable-nodpi").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "assets/icon.png", res / "drawable-nodpi/voice_icon.png")
    run(BT / "aapt2", "compile", "--no-crunch", "--dir", res, "-o", work / "res.zip")
    raw = work / "unsigned.apk"
    run(BT / "aapt2", "link", "--manifest", SRC / "AndroidManifest.xml", "-I", PLATFORM,
        "-o", raw, work / "res.zip")
    with zipfile.ZipFile(raw, "a", compression=zipfile.ZIP_STORED) as apk:
        apk.write(dex / "classes.dex", "classes.dex")
        for so in sorted(lib.glob("*.so")):
            apk.write(so, str(so.relative_to(work)))
        for weight in weights:
            apk.write(weight, "assets/" + weight.name, compress_type=zipfile.ZIP_DEFLATED)
        bundle_sensevoice(apk, sensevoice)
        for notice in ("models-Apache-2.0.txt", "models-NOTICE.txt", "SenseVoice-MODEL_LICENSE.md"):
            apk.write(ROOT / "android" / "licenses" / notice, "assets/" + notice)
        for source, target in distribution_notices():
            apk.write(source, target, compress_type=zipfile.ZIP_DEFLATED)
        apk.write(work / "model.sha256", "assets/model.sha256")
        apk.write(work / "models.json", "assets/models.json")
        apk.write(license_file, "assets/llama-LICENSE.txt")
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
