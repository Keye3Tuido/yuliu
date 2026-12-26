package io.yuliu.mobile;

import android.content.*;
import org.json.*;
import java.io.*;
import java.util.*;

/** Private model catalog. Only published, initialized directories can be selected. */
final class ModelLibrary {
    static final String ASR="speech", FIX="fix", DEFAULT="default", OFF="off";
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
    }
    JSONObject spec(String kind) { return manifest.optJSONObject(kind); }
    JSONArray parts(String kind) { return spec(kind).optJSONArray("files"); }
    String selected(String kind) { return prefs.getString(kind, ASR.equals(kind) ? DEFAULT : OFF); }
    JSONObject get(String id) {
        try { return new JSONObject(prefs.getString("card." + id, "{}")); }
        catch (JSONException bad) { return new JSONObject(); }
    }
    JSONObject active(String kind) { return get(selected(kind)); }
    boolean remote(String kind) { return active(kind).has("endpoint"); }
    String title(String kind) {
        String id = selected(kind);
        return OFF.equals(id) ? "关闭" : get(id).optString("name", spec(kind).optString("title")).split(" · ")[0];
    }
    String traffic() {
        boolean a=remote(ASR), b=remote(FIX);
        return a && b ? "语音、文字发往所选服务" : a ? "语音发往所选服务" : b ? "文字发往所选服务" : "本地识别 · 不上传";
    }
    File dir(String kind, String id) {
        if (DEFAULT.equals(id)) return new File(app.getNoBackupFilesDir(), ASR.equals(kind) ? "asr" : "fix");
        if (!id.matches("[a-f0-9]{32}")) throw new IllegalArgumentException("无效模型");
        return new File(root, id);
    }
    File file(String kind, String id, int index) {
        return new File(dir(kind,id), parts(kind).optJSONObject(index).optString("name"));
    }
    boolean ready(String kind, String id) {
        if (OFF.equals(id) || get(id).has("endpoint")) return true;
        if (DEFAULT.equals(id) && ASR.equals(kind)) return true;
        for (int i=0; i<parts(kind).length(); ++i) {
            File f = file(kind,id,i);
            if (!f.isFile() || f.length()==0 || DEFAULT.equals(id) && f.length()!=parts(kind).optJSONObject(i).optLong("size")) return false;
        }
        return true;
    }
    List<String> ids(String kind) {
        ArrayList<String> result = new ArrayList<>();
        result.add(DEFAULT);
        for (String key : prefs.getAll().keySet()) if (key.startsWith("card.")
                && get(key.substring(5)).optString("kind").equals(kind)) result.add(key.substring(5));
        return result;
    }
    void save(String id, JSONObject meta) { prefs.edit().putString("card."+id,meta.toString()).apply(); }
    void select(String kind, String id) {
        if (OFF.equals(id) && !FIX.equals(kind) || !ready(kind,id)) throw new IllegalStateException("请先下载或导入模型");
        if (!DEFAULT.equals(id) && !OFF.equals(id) && !kind.equals(get(id).optString("kind"))) throw new IllegalArgumentException("模型类别不符");
        if (!prefs.edit().putString(kind,id).commit()) throw new IllegalStateException("模型设置未能保存");
    }
    static String fresh() { return UUID.randomUUID().toString().replace("-", ""); }
    void remove(String kind,String id) {
        if (selected(kind).equals(id) || DEFAULT.equals(id) && ASR.equals(kind)) throw new IllegalStateException("请先切换到其他模型");
        if (!get(id).has("endpoint")) {
            File home=dir(kind,id); File[] children=home.listFiles();
            if (children!=null) for (File f : children) if (!f.delete()) throw new IllegalStateException("删除失败");
            if (home.exists() && !home.delete()) throw new IllegalStateException("目录仍在使用");
        }
        prefs.edit().remove("card."+id).apply();
    }
}
