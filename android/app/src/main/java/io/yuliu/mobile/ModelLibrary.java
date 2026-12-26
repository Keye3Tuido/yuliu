package io.yuliu.mobile;

import android.content.*;
import org.json.*;
import java.io.*;
import java.util.*;

/** Private model catalog. Only published, initialized directories can be selected. */
final class ModelLibrary {
    static final String ASR="speech", FIX="fix", DEFAULT="default", OFF="off";
    static final String SENSE="sensevoice";
    private static final String DUAL="speech.dual";
    private static final String PREPARED="bundled.prepared.v1", FIX_REMOVED="fix.removed";
    // Only the instrumentation wrapper implements this, never an app preference.
    interface CustomCardProbe {}
    final Context app;
    final SharedPreferences prefs;
    final File root;
    final JSONObject manifest;
    ModelLibrary(Context context) {
        app = context.getApplicationContext();
        prefs = app.getSharedPreferences("model-cards", Context.MODE_PRIVATE);
        root = new File(app.getNoBackupFilesDir(), "models");
        try (InputStream in = app.getAssets().open("models.json")) {
            ByteArrayOutputStream bytes=new ByteArrayOutputStream(); byte[] data=new byte[4096];
            for (int n; (n=in.read(data))!=-1;) bytes.write(data,0,n);
            manifest=new JSONObject(bytes.toString("UTF-8"));
        } catch (Exception bad) { throw new IllegalStateException("模型清单无效", bad); }
        migrateOrganizing();
    }
    JSONObject spec(String kind) { return manifest.optJSONObject(kind); }
    JSONArray parts(String kind) { return spec(kind).optJSONArray("files"); }
    String selected(String kind) {
        String fallback=ASR.equals(kind) ? DEFAULT : OFF;
        String id=prefs.getString(kind,fallback);
        // Keep saved cards intact without reactivating an old service.
        if (app instanceof CustomCardProbe || DEFAULT.equals(id) || builtInSpeech(kind,id)) return id;
        return fallback;
    }
    boolean prepared() { return prefs.getBoolean(PREPARED,false); }
    void markPrepared() { prefs.edit().putBoolean(PREPARED,true).apply(); }
    boolean prepareCorrection() {
        // Old versions left fix=off after the user disabled and removed Qwen.
        return !prefs.getBoolean(FIX_REMOVED,false) && (!prefs.contains(FIX) || DEFAULT.equals(selected(FIX)));
    }
    boolean dual() {
        // Older installs stored the primary ID but had no explicit dual preference.
        return DEFAULT.equals(selected(ASR)) && prefs.getBoolean(DUAL,true);
    }
    private static boolean builtInSpeech(String kind,String id) {
        return ASR.equals(kind) && (DEFAULT.equals(id) || SENSE.equals(id));
    }

    private void migrateOrganizing() {
        if (!prefs.contains("organizing.enabled") && !prefs.contains("organizing.prompt")) return;
        // Do not share a legacy prompt with every service, or change the selected model.
        String id=prefs.getString(FIX,OFF);
        if (!DEFAULT.equals(id) && !FIX.equals(get(id).optString("kind"))) id=DEFAULT;
        String key=ModelCardSettings.prefix(FIX,id);
        SharedPreferences.Editor edit=prefs.edit();
        if (!prefs.contains(key+"mode")) {
            ModelCardSettings.legacy(prefs.getBoolean("organizing.enabled",false),
                    prefs.getString("organizing.prompt","")).write(key,edit::putString);
        }
        edit.remove("organizing.enabled").remove("organizing.prompt").apply();
    }

    ModelCardSettings settings(String kind,String id) {
        return ModelCardSettings.read(ModelCardSettings.prefix(kind,id),prefs::getString);
    }
    void saveSettings(String kind,String id,ModelCardSettings settings) {
        SharedPreferences.Editor edit=prefs.edit();
        settings.write(ModelCardSettings.prefix(kind,id),edit::putString);
        edit.apply();
    }
    String cleanupFor(String fixId) {
        return OFF.equals(fixId) ? "" : settings(FIX,fixId).cleanup();
    }
    String translationTarget(String fixId) {
        return OFF.equals(fixId) ? "" : settings(FIX,fixId).translation();
    }

    JSONObject get(String id) {
        try { return new JSONObject(prefs.getString("card." + id, "{}")); }
        catch (JSONException bad) { return new JSONObject(); }
    }
    JSONObject active(String kind) { return get(selected(kind)); }
    boolean remote(String kind) { return app instanceof CustomCardProbe && active(kind).has("endpoint"); }
    String title(String kind) {
        String id = selected(kind);
        if (ASR.equals(kind)) {
            if (dual()) return "X-ASR + SenseVoice";
            if (SENSE.equals(id)) return "SenseVoiceSmall";
        }
        return OFF.equals(id) ? "关闭" : get(id).optString("name", spec(kind).optString("title")).split(" · ")[0];
    }
    String traffic() {
        boolean a=remote(ASR), b=remote(FIX);
        return a && b ? "语音、文字发往所选服务" : a ? "语音发往所选服务" : b ? "文字发往所选服务" : "本地识别 · 不上传";
    }
    File dir(String kind, String id) {
        if (ASR.equals(kind) && SENSE.equals(id)) return new File(app.getNoBackupFilesDir(), SENSE);
        if (DEFAULT.equals(id)) return new File(app.getNoBackupFilesDir(), ASR.equals(kind) ? "asr" : "fix");
        if (!id.matches("[a-f0-9]{32}")) throw new IllegalArgumentException("无效模型");
        return new File(root, id);
    }
    File file(String kind, String id, int index) {
        return new File(dir(kind,id), parts(kind).optJSONObject(index).optString("name"));
    }
    boolean ready(String kind, String id) {
        if (builtInSpeech(kind,id)) return true;
        if (SENSE.equals(id)) return false;
        if (OFF.equals(id) || get(id).has("endpoint")) return true;
        for (int i=0; i<parts(kind).length(); ++i) {
            File f = file(kind,id,i);
            if (!f.isFile() || f.length()==0 || DEFAULT.equals(id) && f.length()!=parts(kind).optJSONObject(i).optLong("size")) return false;
        }
        return true;
    }
    List<String> ids(String kind) {
        return ASR.equals(kind) ? Arrays.asList(DEFAULT,SENSE) : Collections.singletonList(DEFAULT);
    }
    void save(String id, JSONObject meta) { prefs.edit().putString("card."+id,meta.toString()).apply(); }
    void select(String kind, String id) {
        select(kind,id,false);
    }
    void selectDual() { select(ASR,DEFAULT,true); }
    private void select(String kind, String id, boolean dual) {
        if (OFF.equals(id) && !FIX.equals(kind) || !ready(kind,id)) throw new IllegalStateException("模型尚未准备好");
        if (!DEFAULT.equals(id) && !OFF.equals(id) && !builtInSpeech(kind,id) && !kind.equals(get(id).optString("kind"))) throw new IllegalArgumentException("模型类别不符");
        SharedPreferences.Editor edit=prefs.edit().putString(kind,id);
        if (ASR.equals(kind)) edit.putBoolean(DUAL,dual);
        if (FIX.equals(kind) && DEFAULT.equals(id)) edit.remove(FIX_REMOVED);
        if (!edit.commit()) throw new IllegalStateException("模型设置未能保存");
    }
    static String fresh() { return UUID.randomUUID().toString().replace("-", ""); }
    void remove(String kind,String id) {
        if (builtInSpeech(kind,id)) throw new IllegalStateException("内置识别模型不能删除");
        if (selected(kind).equals(id)) throw new IllegalStateException("请先切换到其他模型");
        if (!get(id).has("endpoint")) {
            File home=dir(kind,id); File[] children=home.listFiles();
            if (children!=null) for (File f : children) if (!f.delete()) throw new IllegalStateException("删除失败");
            if (home.exists() && !home.delete()) throw new IllegalStateException("目录仍在使用");
        }
        SharedPreferences.Editor edit=prefs.edit().remove("card."+id);
        if (FIX.equals(kind) && DEFAULT.equals(id)) edit.putBoolean(FIX_REMOVED,true);
        if (!DEFAULT.equals(id)) {
            String prefix=ModelCardSettings.prefix(kind,id);
            for (String key:prefs.getAll().keySet()) if (key.startsWith(prefix)) edit.remove(key);
        }
        edit.apply();
    }
}
