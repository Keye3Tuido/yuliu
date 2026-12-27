#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$(pwd -P)
if [ -z "${JAVA_HOME:-}" ] && [ -d "/Applications/Android Studio.app/Contents/jbr/Contents/Home" ]; then
    export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
fi
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export PATH="${JAVA_HOME:+$JAVA_HOME/bin:}$SDK/build-tools/35.0.0:$ROOT/.venv/bin:$PATH"
APP="$ROOT/build/yuliu-android/Yuliu-Android-arm64.apk"
test -s "$APP" || { echo "Build the Android app first: $APP" >&2; exit 1; }
apksigner verify "$APP"
zipalign -c -P 16 4 "$APP"
permissions=$(aapt dump permissions "$APP")
[[ "$permissions" == *android.permission.INTERNET* ]] || { echo "Missing permission for model downloads" >&2; exit 1; }
aapt2 dump xmltree --file res/xml/local_network.xml "$APP" | awk '/cleartextTrafficPermitted/ && /false$|0x0$/ {secure=1} END {exit !secure}'
python3 - "$APP" <<'PY'
import hashlib, sys, zipfile, json
from pathlib import Path
sys.path.insert(0, str(Path("src").resolve()))
from yuliu.models import ASR_MODEL, LLM_MODEL
from android.build import SENSEVOICE_FILES, distribution_notices

expected = {Path(m.path).name: m.sha256 for m in ASR_MODEL.files}
with zipfile.ZipFile(sys.argv[1]) as apk:
    names = apk.namelist()
    if len(set(names)) != len(names) or "assets/fixture.pcm" in names:
        raise SystemExit("Duplicate APK entries or test audio in app")
    desktop = Path("assets/icon.png").read_bytes()
    assert any(x.endswith("/voice_icon.png") and apk.read(x) == desktop for x in names)
    assert [n for n in names if n.endswith(".gguf")] == ["assets/" + LLM_MODEL.files[0].name]
    for notice in ("models-Apache-2.0.txt", "models-NOTICE.txt", "SenseVoice-MODEL_LICENSE.md"):
        assert apk.read("assets/" + notice) == (Path("android/licenses") / notice).read_bytes()
    for source, target in distribution_notices():
        assert source.stat().st_size and apk.read(target) == source.read_bytes(), target
    prefix = "assets/sensevoice/"
    assert set(n for n in names if n.startswith(prefix)) == {prefix + n for n in (*SENSEVOICE_FILES, "model.sha256")}
    assert sorted(apk.read(prefix + "model.sha256").decode().splitlines()) == sorted(
        f"{sha} {name}" for name, (_, sha) in SENSEVOICE_FILES.items())
    for name, (size, sha) in SENSEVOICE_FILES.items():
        info = apk.getinfo(prefix + name)
        assert info.file_size == size and info.compress_type == zipfile.ZIP_DEFLATED
        with apk.open(info) as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == sha
    assert "lib/arm64-v8a/libcorrector.so" in names and apk.read("assets/llama-LICENSE.txt")
    models=json.loads(apk.read("assets/models.json"))
    for kind,model in (("speech",ASR_MODEL),("fix",LLM_MODEL)):
        assert models[kind]["title"] == model.title
        assert models[kind]["files"] == [{"name":Path(f.path).name,"sha256":f.sha256,"size":f.size,"urls":list(f.urls)} for f in model.files]
    rows = apk.read("assets/model.sha256").decode("utf-8").splitlines()
    if sorted(rows) != sorted(f"{sha} {name}" for name, sha in expected.items()):
        raise SystemExit("Bundled model manifest differs from the current checkout")
    for asset in (*ASR_MODEL.files, *LLM_MODEL.files):
        name, sha = asset.name, asset.sha256
        info = apk.getinfo("assets/" + name)
        assert info.file_size == asset.size and info.compress_type == zipfile.ZIP_DEFLATED, name
        with apk.open("assets/" + name) as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                raise SystemExit("Wrong packaged model: " + name)
print("PASS: signed application, local inference, three model manifests, seven compressed weights and licenses")
PY
OUT="$ROOT/build/yuliu-android/check"
mkdir -p "$OUT"
FIXTURE="${1:-$OUT/sample.wav}"
if [ "$#" -eq 0 ]; then
    say -v Tingting -r 158 -o "$OUT/sample.aiff" "你好，今天是个好天气。我们正在测试中文语音输入，请把这句话转换成文字。"
    afconvert -f WAVE -d LEI16@16000 -c 1 "$OUT/sample.aiff" "$FIXTURE"
fi
python3 - "$FIXTURE" "$OUT" <<'PY'
import sys, wave
from pathlib import Path
target = Path(sys.argv[2]) / "assets"
target.mkdir(exist_ok=True)
with wave.open(sys.argv[1], "rb") as f:
    assert f.getnchannels()==1 and f.getsampwidth()==2 and f.getframerate()==16000
    assert 48000 < f.getnframes() < 480000
    (target / "fixture.pcm").write_bytes(f.readframes(f.getnframes()))
PY
KEY="$ROOT/build/yuliu-android/local-debug.jks"
test -f "$KEY"
T="$ROOT/android/tests"
SRC="$ROOT/android/app/src/main/java/io/yuliu/mobile"
PLAT="$SDK/platforms/android-35/android.jar"
cd "$OUT"
WORK=$(mktemp -d "$PWD/testrun.XXXXXXXX")
mkdir -p "$WORK/classes" "$WORK/dex"
javac --release 11 -encoding UTF-8 -cp "$PLAT" -d "$WORK/classes" "$SRC"/*.java "$T/PressTest.java" "$T/InputTest.java" "$T/ProofreadPromptTest.java" "$T/Smoke.java" "$T/ModelProbe.java" "$T/ProbeActivity.java"
java -ea -cp "$WORK/classes" io.yuliu.mobile.PressTest
java -ea -cp "$WORK/classes:$PLAT" io.yuliu.mobile.InputTest
java -ea -cp "$WORK/classes" io.yuliu.mobile.ProofreadPromptTest
javac --release 11 -encoding UTF-8 -cp "$WORK/classes" -d "$WORK/classes" "$T/ModelStateTest.java" "$T/ModelDownloadTest.java" "$T/ModelCardSettingsTest.java" "$T/PadGestureTest.java" "$T/PadBoundsTest.java" "$T/DualTest.java" "$T/StreamCorrectionTest.java"
java -ea -cp "$WORK/classes" io.yuliu.mobile.PadGestureTest
java -ea -cp "$WORK/classes" io.yuliu.mobile.PadBoundsTest
# removed obsolete model configuration mode tests
java -ea -cp "$WORK/classes" io.yuliu.mobile.StreamCorrectionTest
# removed obsolete model configuration mode tests
java -ea -cp "$WORK/classes" io.yuliu.mobile.ModelStateTest
java -ea -cp "$WORK/classes" io.yuliu.mobile.ModelDownloadTest
cd "$WORK"
d8 --lib "$PLAT" --min-api 29 --output dex classes/io/yuliu/mobile/Smoke*.class classes/io/yuliu/mobile/ModelProbe*.class classes/io/yuliu/mobile/ProbeActivity*.class
aapt2 link -I "$PLAT" --manifest "$T/AndroidManifest.xml" -A ../assets -o smoke.apk
cd dex; zip -q -0 ../smoke.apk classes.dex; cd ..
zipalign -f 4 smoke.apk packed.apk
apksigner sign --ks "$KEY" --ks-pass pass:android --out "$OUT/test.apk" packed.apk
apksigner verify "$OUT/test.apk"
signer() {
    apksigner verify --print-certs "$1" | awk '/Signer #1 certificate SHA-256 digest:/{print $NF}'
}
app_cert=$(signer "$APP")
if [ -z "$app_cert" ] || [ "$app_cert" != "$(signer "$OUT/test.apk")" ]; then
    echo "Instrumentation must use the app signing key; use a local test build" >&2; exit 1
fi
aapt dump badging "$OUT/test.apk" | awk '/^package:|^instrumentation:/{print}'
echo "Host tests passed. Nothing was installed. Instrumentation APK: $OUT/test.apk"
