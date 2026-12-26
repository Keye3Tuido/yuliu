package io.yuliu.mobile;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Checks only the Android item in a verified, public GitHub release catalog. */
final class AndroidUpdates {
    private static final String REPO = "Keye3Tuido/yuliu";
    private static final String RELEASES = "https://github.com/" + REPO + "/releases/";
    private static final String LATEST = "https://api.github.com/repos/" + REPO + "/releases/latest";
    private static final String INDEX = "platform-versions.json";
    private static final int RELEASE_LIMIT = 1024 * 1024, INDEX_LIMIT = 64 * 1024;
    private static final Pattern TAG = Pattern.compile("v[0-9]+[.][0-9]+[.][0-9]+|batch-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2,}");
    private static final Pattern VERSION = Pattern.compile("[0-9]{1,9}[.][0-9]{1,9}[.][0-9]{1,9}");
    private static final Pattern HASH = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern COMMIT = Pattern.compile("[0-9a-f]{40}");

    enum State { NO_CATALOG, UP_TO_DATE, AVAILABLE }

    static final class Result {
        final State state;
        final String version, downloadUrl;

        private Result(State state, String version, String downloadUrl) {
            this.state = state;
            this.version = version;
            this.downloadUrl = downloadUrl;
        }
    }

    private static final Result NO_CATALOG = new Result(State.NO_CATALOG, "", "");
    private static final Result UP_TO_DATE = new Result(State.UP_TO_DATE, "", "");

    private AndroidUpdates() {}

    static Result check(long installedCode) throws IOException, JSONException {
        byte[] body = fetch(LATEST, RELEASE_LIMIT, false);
        if (body == null) return NO_CATALOG;
        JSONObject release = json(body);
        String tag = releaseTag(release);
        JSONObject indexAsset = asset(release, INDEX);
        if (indexAsset == null) return NO_CATALOG;
        String url = validateAsset(tag, INDEX, indexAsset);
        require(integer(indexAsset, "size") <= INDEX_LIMIT);
        return inspect(release, fetch(url, INDEX_LIMIT, true), installedCode);
    }

    // The only test seam: feed the same metadata and exact catalog bytes without network I/O.
    static Result inspect(JSONObject release, byte[] index, long installedCode) throws IOException, JSONException {
        String tag = releaseTag(release);
        JSONObject indexAsset = asset(release, INDEX);
        if (indexAsset == null) return NO_CATALOG;
        validateAsset(tag, INDEX, indexAsset);
        require(index != null && index.length <= INDEX_LIMIT && index.length == integer(indexAsset, "size"));
        require(digest(index).equals(indexAsset.optString("digest")));

        JSONObject catalog = json(index);
        require(integer(catalog, "schema") == 1 && "release-inventory".equals(catalog.opt("kind"))
                && tag.equals(catalog.opt("batch")));
        JSONArray platforms = catalog.getJSONArray("platforms");
        JSONObject target = null;
        for (int i = 0; i < platforms.length(); i++) {
            JSONObject row = platforms.getJSONObject(i);
            if ("android".equals(row.opt("platform")) && "arm64-v8a".equals(row.opt("arch"))) {
                require(target == null);
                target = row;
            }
        }
        if (target == null) return NO_CATALOG;

        long versionCode = integer(target, "versionCode");
        String version = target.optString("version"), name = target.optString("name"), hash = target.optString("sha256");
        require(versionCode > 0 && versionCode <= 2100000000 && installedCode > 0 && VERSION.matcher(version).matches());
        String base = "Yuliu-Android-v" + version + "-arm64";
        boolean apk = (base + ".apk").equals(name);
        require((apk || (base + ".zip").equals(name)) && HASH.matcher(hash).matches()
                && COMMIT.matcher(target.optString("sourceCommit")).matches());
        JSONObject packageAsset = asset(release, name);
        require(packageAsset != null);
        String downloadUrl = validateAsset(tag, name, packageAsset);
        require(downloadUrl.equals(target.opt("url")));
        require(integer(target, "size") == integer(packageAsset, "size")
                && ("sha256:" + hash).equals(packageAsset.opt("digest")));
        // Older batches included the APK and notices in a ZIP. Keep their release-page instructions.
        if (versionCode <= installedCode) return UP_TO_DATE;
        return new Result(State.AVAILABLE, version, apk ? downloadUrl : RELEASES + "tag/" + tag);
    }

    private static String releaseTag(JSONObject release) throws IOException {
        require(Boolean.FALSE.equals(release.opt("draft")) && Boolean.FALSE.equals(release.opt("prerelease")));
        String tag = release.optString("tag_name");
        require(tag.length() <= 100 && TAG.matcher(tag).matches());
        return tag;
    }

    private static JSONObject asset(JSONObject release, String name) throws IOException, JSONException {
        JSONArray assets = release.getJSONArray("assets");
        JSONObject match = null;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject candidate = assets.getJSONObject(i);
            if (name.equals(candidate.opt("name"))) {
                require(match == null);
                match = candidate;
            }
        }
        return match;
    }

    private static String validateAsset(String tag, String name, JSONObject asset) throws IOException {
        String expected = RELEASES + "download/" + tag + "/" + name;
        String digest = asset.optString("digest");
        require(expected.equals(asset.opt("browser_download_url")) && "uploaded".equals(asset.opt("state"))
                && digest.startsWith("sha256:") && HASH.matcher(digest.substring(7)).matches()
                && integer(asset, "size") > 0);
        return expected;
    }

    private static long integer(JSONObject obj, String key) throws IOException {
        Object value = obj.opt(key);
        require(value instanceof Integer || value instanceof Long);
        return ((Number) value).longValue();
    }

    private static JSONObject json(byte[] bytes) throws IOException, JSONException {
        return new JSONObject(StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString());
    }

    private static void require(boolean valid) throws IOException {
        if (!valid) throw new IOException("Invalid release metadata");
    }

    private static String digest(byte[] data) throws IOException {
        try {
            StringBuilder out = new StringBuilder("sha256:");
            for (byte b : MessageDigest.getInstance("SHA-256").digest(data)) {
                out.append(Character.forDigit((b & 255) >>> 4, 16)).append(Character.forDigit(b & 15, 16));
            }
            return out.toString();
        } catch (NoSuchAlgorithmException impossible) {
            throw new IOException("Unable to verify release catalog", impossible);
        }
    }

    static boolean trustedAssetRedirect(String location) {
        if (location == null) return false;
        try {
            URI url = new URI(location);
            String host = url.getHost();
            return "https".equals(url.getScheme()) && url.getPort() == -1 && url.getRawUserInfo() == null
                    && url.getRawFragment() == null && ("release-assets.githubusercontent.com".equals(host)
                    || "objects.githubusercontent.com".equals(host));
        } catch (URISyntaxException bad) {
            return false;
        }
    }

    // Only the known API endpoint and the verified GitHub catalog URL enter this method.
    private static byte[] fetch(String url, int limit, boolean asset) throws IOException {
        long deadline = System.nanoTime() + 20_000_000_000L;
        for (int redirects = 0; ; redirects++) {
            HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
            try {
                connection.setInstanceFollowRedirects(false);
                connection.setUseCaches(false);
                connection.setConnectTimeout(5000);
                connection.setReadTimeout(5000);
                connection.setRequestProperty("User-Agent", "Yuliu-Android-Updater");
                connection.setRequestProperty("Accept-Encoding", "identity");
                connection.setRequestProperty("Accept", asset ? "application/octet-stream" : "application/vnd.github+json");
                int status = connection.getResponseCode();
                if (!asset && status == HttpURLConnection.HTTP_NOT_FOUND) return null;
                if (asset && redirects == 0 && (status == 301 || status == 302 || status == 303 || status == 307 || status == 308)) {
                    url = connection.getHeaderField("Location");
                    if (!trustedAssetRedirect(url)) throw new IOException("Untrusted release download redirect");
                    continue;
                }
                if (status != HttpURLConnection.HTTP_OK) throw new IOException("Release service unavailable");
                if (connection.getContentLengthLong() > limit) throw new IOException("Oversized release response");
                try (InputStream stream = connection.getInputStream(); ByteArrayOutputStream data = new ByteArrayOutputStream()) {
                    byte[] buffer = new byte[4096];
                    for (int n; (n = stream.read(buffer)) != -1; ) {
                        if (data.size() + n > limit || System.nanoTime() >= deadline) throw new IOException("Release response exceeded budget");
                        data.write(buffer, 0, n);
                    }
                    return data.toByteArray();
                }
            } finally {
                connection.disconnect();
            }
        }
    }
}
