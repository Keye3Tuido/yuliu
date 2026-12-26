package io.yuliu.mobile;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Run on the JVM with a real org.json implementation on the class path, not android.jar stubs. */
public final class AndroidUpdatesTest {
    private static final String ROOT = "https://github.com/Keye3Tuido/yuliu/releases/";
    private static final String TAG = "batch-2026-12-26-01", INDEX = "platform-versions.json";
    private static final String APK = "Yuliu-Android-v0.4.0-arm64.apk";
    private static final String SHA = "a".repeat(64);

    private static JSONObject row(String platform, String arch, long code) throws JSONException {
        return row(platform, arch, code, "0.4.0");
    }

    private static JSONObject row(String platform, String arch, long code, String version) throws JSONException {
        String name = "Yuliu-Android-v" + version + "-arm64.apk";
        return new JSONObject().put("platform", platform).put("arch", arch).put("version", version)
                .put("versionCode", code).put("name", name).put("size", 999L).put("sha256", SHA)
                .put("url", ROOT + "download/" + TAG + "/" + name).put("sourceCommit", "b".repeat(40));
    }

    private static JSONObject catalog(JSONObject... rows) throws JSONException {
        JSONArray platforms = new JSONArray();
        for (JSONObject row : rows) platforms.put(row);
        return new JSONObject().put("schema", 1).put("kind", "release-inventory").put("batch", TAG).put("platforms", platforms);
    }

    private static String checksum(byte[] bytes) throws Exception {
        StringBuilder hash = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(bytes)) hash.append(String.format("%02x", b & 255));
        return hash.toString();
    }

    private static JSONObject asset(String name, long size, String hash) throws JSONException {
        return new JSONObject().put("name", name).put("state", "uploaded").put("size", size)
                .put("digest", "sha256:" + hash).put("browser_download_url", ROOT + "download/" + TAG + "/" + name);
    }

    private static JSONObject release(byte[] index) throws Exception {
        return new JSONObject().put("tag_name", TAG).put("prerelease", false).put("draft", false).put("assets", new JSONArray()
                .put(asset(APK, 999, SHA)).put(asset(INDEX, index.length, checksum(index))));
    }

    private static byte[] bytes(JSONObject obj) { return obj.toString().getBytes(StandardCharsets.UTF_8); }

    private static AndroidUpdates.Result inspect(JSONObject obj, long installed) throws Exception {
        byte[] data = bytes(obj);
        return AndroidUpdates.inspect(release(data), data, installed);
    }

    private static void check(boolean condition) {
        if (!condition) throw new AssertionError("Unexpected update-check result");
    }

    private interface Checked { void run() throws Exception; }

    private static void rejects(Checked test) throws Exception {
        try { test.run(); }
        catch (IOException | JSONException expected) { return; }
        throw new AssertionError("Invalid release metadata accepted");
    }

    public static void main(String[] args) throws Exception {
        JSONObject android = row("android", "arm64-v8a", 4);
        JSONObject otherArch = row("android", "x86_64", 100), windows = row("windows", "x64", 200);
        JSONObject all = catalog(windows, android, otherArch);
        AndroidUpdates.Result update = inspect(all, 3);
        check(update.state == AndroidUpdates.State.AVAILABLE && update.version.equals("0.4.0")
                && update.downloadUrl.equals(ROOT + "download/" + TAG + "/" + APK));
        check(inspectPackage("Yuliu-Android-v0.4.0-arm64.zip").downloadUrl.equals(ROOT + "tag/" + TAG));
        rejects(() -> inspectPackage("Yuliu-Android-v0.4.1-arm64.apk"));
        rejects(() -> inspectPackage("Yuliu-Android-v0.4.0-arm64.apk.exe"));
        rejects(() -> inspectPackage("../" + APK));
        check(inspect(all, 4).state == AndroidUpdates.State.UP_TO_DATE);
        check(inspect(all, 5).state == AndroidUpdates.State.UP_TO_DATE);
        check(inspect(catalog(windows, otherArch), 3).state == AndroidUpdates.State.NO_CATALOG);
        check(compareWithDivergentName("99.0.0", 3, 3).state
                == AndroidUpdates.State.UP_TO_DATE);
        check(compareWithDivergentName("0.1.0", 5, 4).state
                == AndroidUpdates.State.AVAILABLE);
        byte[] data = bytes(all);
        JSONObject noCatalog = release(data); noCatalog.getJSONArray("assets").remove(1);
        check(AndroidUpdates.inspect(noCatalog, null, 3).state == AndroidUpdates.State.NO_CATALOG);
        rejects(() -> AndroidUpdates.inspect(release(data).put("draft", true), data, 3));
        rejects(() -> AndroidUpdates.inspect(release(data).put("prerelease", true), data, 3));
        rejects(() -> AndroidUpdates.inspect(release(data).put("tag_name", "unrecognized"), data, 3));
        rejects(() -> inspect(catalog(android).put("batch", "batch-2026-12-25-01"), 3));
        rejects(() -> inspect(catalog(android).put("schema", "1"), 3));
        rejects(() -> inspect(catalog(android, android), 3));
        rejects(() -> inspect(catalog(row("android", "arm64-v8a", 4).put("versionCode", "4")), 3));
        rejects(() -> inspect(catalog(row("android", "arm64-v8a", 4).put("url", "https://untrusted.test/android.apk")), 3));
        byte[] valid = bytes(all);
        JSONObject external = release(valid);
        external.getJSONArray("assets").getJSONObject(0).put("browser_download_url", "https://untrusted.test/" + APK);
        rejects(() -> AndroidUpdates.inspect(external, valid, 3));
        rejects(() -> inspect(catalog(row("android", "arm64-v8a", 4).put("size", 998)), 3));
        rejects(() -> inspect(catalog(row("android", "arm64-v8a", 4).put("sha256", "0".repeat(64))), 3));
        String macName = "Yuliu-macOS-arm64.zip";
        byte[] wrongPackage = bytes(catalog(row("android", "arm64-v8a", 4).put("name", macName)
                .put("url", ROOT + "download/" + TAG + "/" + macName)));
        JSONObject macRelease = release(wrongPackage);
        macRelease.getJSONArray("assets").put(0, asset(macName, 999, SHA));
        rejects(() -> AndroidUpdates.inspect(macRelease, wrongPackage, 3));
        JSONObject missingPackage = release(data); missingPackage.getJSONArray("assets").remove(0);
        rejects(() -> AndroidUpdates.inspect(missingPackage, data, 3));
        JSONObject wrongIndexUrl = release(data);
        wrongIndexUrl.getJSONArray("assets").getJSONObject(1).put("browser_download_url", "https://untrusted.test/index.json");
        rejects(() -> AndroidUpdates.inspect(wrongIndexUrl, data, 3));
        JSONObject wrongState = release(data); wrongState.getJSONArray("assets").getJSONObject(0).put("state", "starter");
        rejects(() -> AndroidUpdates.inspect(wrongState, data, 3));
        byte[] tampered = data.clone(); tampered[0] = 0;
        rejects(() -> AndroidUpdates.inspect(release(data), tampered, 3));
        byte[] tooLarge = new byte[64 * 1024 + 1];
        rejects(() -> AndroidUpdates.inspect(release(tooLarge), tooLarge, 3));
        check(AndroidUpdates.trustedAssetRedirect("https://release-assets.githubusercontent.com/part?signature=a"));
        check(!AndroidUpdates.trustedAssetRedirect("http://release-assets.githubusercontent.com/part"));
        check(!AndroidUpdates.trustedAssetRedirect("https://release-assets.githubusercontent.com.bad.test/part"));
        check(!AndroidUpdates.trustedAssetRedirect("https://user@release-assets.githubusercontent.com/part"));
        check(!AndroidUpdates.trustedAssetRedirect("https://release-assets.githubusercontent.com:8080/part"));
        check(!AndroidUpdates.trustedAssetRedirect("/other"));
        System.out.println("PASS: Android update versionCode, trusted metadata and negative cases");
    }

    private static AndroidUpdates.Result inspectPackage(String name) throws Exception {
        JSONObject item = row("android", "arm64-v8a", 4).put("name", name)
                .put("url", ROOT + "download/" + TAG + "/" + name);
        byte[] data = bytes(catalog(item));
        JSONObject metadata = release(data);
        metadata.getJSONArray("assets").put(0, asset(name, 999, SHA));
        return AndroidUpdates.inspect(metadata, data, 3);
    }

    private static AndroidUpdates.Result compareWithDivergentName(String version, long code, long installed) throws Exception {
        JSONObject item = row("android", "arm64-v8a", code, version);
        byte[] data = bytes(catalog(item));
        JSONObject metadata = release(data);
        metadata.getJSONArray("assets").put(0, asset(item.getString("name"), 999, SHA));
        return AndroidUpdates.inspect(metadata, data, installed);
    }
}
