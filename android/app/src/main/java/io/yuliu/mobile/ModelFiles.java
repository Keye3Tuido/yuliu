package io.yuliu.mobile;

import android.net.Uri;
import org.json.*;
import java.io.*;
import java.net.*;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.*;

/** A single transfer stages files privately and publishes only after format and engine checks. */
final class ModelFiles {
    static final ExecutorService IO=Executors.newSingleThreadExecutor();
    static volatile ModelFiles running;
    static volatile String progress="";
    static Runnable refresh;
    final ModelLibrary lib;
    final String kind;
    final boolean speech;
    private volatile boolean cancelled;
    private volatile HttpURLConnection connection;
    private long count, next;
    private final Set<String> saved=new HashSet<>();
    private final Map<String,String> hashes=new HashMap<>();
    private final byte[] buffer=new byte[131072];
    private File stage;
    ModelFiles(ModelLibrary l, String k) { lib=l; kind=k; speech=k.equals(ModelLibrary.ASR); }
    static void notifyUi() {
        new android.os.Handler(android.os.Looper.getMainLooper()).post(() -> { if (refresh!=null) refresh.run(); });
    }
    void cancel() {
        cancelled=true; HttpURLConnection c=connection;
        if (c!=null) new Thread(c::disconnect).start();
    }
    private void check() throws IOException { if (cancelled) throw new IOException("已取消"); }
    synchronized static boolean begin(ModelFiles job, String name, String url, Uri local, boolean official) {
        if (running!=null || DictationService.active!=null) return false;
        running=job; progress="准备模型…"; notifyUi();
        IO.execute(() -> {
            try { job.install(name,url,local,official); progress="已校验并启用 · "+name; }
            catch (Exception | LinkageError e) {
                progress=job.cancelled ? "已取消，原设置不变" : e instanceof Problem ? e.getMessage() : "未完成，请检查地址、连接与剩余空间。原设置未变。";
            } finally { running=null; notifyUi(); }
        });
        return true;
    }
    static final class Problem extends IOException { Problem(String message){super(message);} }
    private static void clean(File dir) {
        File[] files=dir.listFiles(); if (files!=null) for (File f:files) f.delete(); dir.delete();
    }
    String install(String name, String url, Uri local, boolean official) throws Exception {
        File home=lib.root; if (!home.isDirectory() && !home.mkdirs()) throw new Problem("无法创建模型目录");
        File[] stale=home.listFiles(f->f.getName().startsWith(".stage-"));
        if (stale!=null) for (File dir:stale) clean(dir);
        String id=official ? ModelLibrary.DEFAULT : ModelLibrary.fresh();
        stage=new File(home,".stage-"+ModelLibrary.fresh());
        if (!stage.mkdir()) throw new Problem("无法准备下载目录");
        try {
            if (local!=null) {
                try (InputStream input=lib.app.getContentResolver().openInputStream(local)) {
                    if (input==null) throw new Problem("无法打开本地文件");
                    ingest(input);
                }
            } else if (!official && !url.endsWith("/")) {
                try (InputStream input=open(url)) { ingest(input); } finally { disconnect(); }
            } else {
                for (int i=0;i<lib.parts(kind).length();++i) {
                    JSONObject part=lib.parts(kind).getJSONObject(i);
                    JSONArray urls=official ? part.getJSONArray("urls") : new JSONArray().put(url+part.getString("name"));
                    for (int j=0; j<urls.length(); ++j) {
                        try (InputStream input=open(urls.getString(j))) {
                            write(input,part,official); break;
                        } catch (IOException e) { check(); if (j+1==urls.length() || e instanceof Problem) throw e; }
                        finally { disconnect(); }
                    }
                }
            }
            check();
            if (saved.size()!=lib.parts(kind).length()) throw new Problem("识别包缺少词表或识别组件");
            progress="校验模型兼容性…"; notifyUi();
            if (speech) {
                try (Recognizer engine=new Recognizer(stage)) { engine.reset(); }
            } else {
                try (LocalCorrection model=new LocalCorrection(new File(stage,partName(0)))) {
                    if (model.infer("你好。").isEmpty()) throw new Problem("修正模型试运行失败，请检查模型和内存");
                }
            }
            check();
            File destination=lib.dir(kind,id);
            if (destination.exists()) {
                if (!official) throw new Problem("目录已存在");
                // The built-in ASR is recoverable from the APK. Never partially replace a live model.
                if (speech) {
                    for (String n:saved) {
                        File src=new File(stage,n), to=new File(destination,n);
                        if (!src.renameTo(to)) throw new Problem("模型替换失败，请重新校验");
                    }
                } else if (!new File(stage,partName(0)).renameTo(new File(destination,partName(0)))) throw new Problem("无法保存修正模型");
            } else if (!stage.renameTo(destination)) throw new Problem("无法保存模型");
            if (!official) lib.save(id, new JSONObject().put("kind",kind).put("name",name).put("origin",local==null?"下载":"本地导入")
                    .put("hashes",new JSONObject(hashes)).put("bytes",count));
            lib.select(kind,id); return id;
        } finally { disconnect(); clean(stage); }
    }
    private InputStream open(String url) throws IOException {
        check(); connection=ModelNetwork.download(url);
        return new BufferedInputStream(connection.getInputStream(),buffer.length);
    }
    private void disconnect(){ if (connection!=null) connection.disconnect(); connection=null; }
    private String partName(int i) { return lib.parts(kind).optJSONObject(i).optString("name"); }
    private void ingest(InputStream stream) throws Exception {
        if (!speech) { write(stream,lib.parts(kind).getJSONObject(0),false);return; }
        try (ZipInputStream zip=new ZipInputStream(new BufferedInputStream(stream))) {
            int entries=0; long skipped=0;
            for (ZipEntry e; (e=zip.getNextEntry())!=null;) {
                check(); if (++entries>128 || e.getName().contains("..") || e.getName().startsWith("/")) throw new Problem("无效 ZIP 目录");
                if (e.isDirectory()) continue;
                String file=new File(e.getName()).getName();
                int i=0; while(i<lib.parts(kind).length() && !partName(i).equals(file)) ++i;
                if (i<lib.parts(kind).length()) write(zip,lib.parts(kind).getJSONObject(i),false);
                else for (int n; (n=zip.read(buffer))!=-1;) { check(); if ((skipped+=n)>8388608) throw new Problem("请只打包四个识别文件"); }
            }
        }
    }
    private void write(InputStream input, JSONObject part, boolean trusted) throws Exception {
        String n=part.getString("name");
        if (saved.contains(n)) throw new Problem("模型内有重复文件");
        long max=trusted ? part.getLong("size") : speech ? 536870912L : 2147483648L;
        File target=new File(stage,n); MessageDigest digest=MessageDigest.getInstance("SHA-256");
        long fileBytes=0;
        try (OutputStream out=new FileOutputStream(target)) {
            for (int read; (read=input.read(buffer))!=-1;) {
                check(); fileBytes+=read; count+=read;
                if (fileBytes>max || count>2400000000L) throw new Problem("文件超过大小上限");
                digest.update(buffer,0,read); out.write(buffer,0,read);
                if (count>=next) { next=count+2097152;progress="正在获取 · "+count/1000000+" MB"; notifyUi(); }
            }
        }
        String sha=String.format(Locale.ROOT,"%064x",new java.math.BigInteger(1,digest.digest()));
        if (fileBytes==0 || trusted && (fileBytes!=max || !sha.equalsIgnoreCase(part.getString("sha256"))))
            throw new Problem("文件大小或 SHA-256 不符，未启用");
        if (!speech) {
            try (DataInputStream f=new DataInputStream(new FileInputStream(target))) {
                if (f.readInt()!=0x47475546) throw new Problem("请选择真实的 GGUF 模型");
            }
        }
        saved.add(n); hashes.put(n,sha);
    }
}
