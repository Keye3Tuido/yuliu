package io.yuliu.mobile;

import android.app.*;
import android.content.*;
import android.os.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/** Synthetic-only instrumentation. No microphone, system settings or external editor. */
final class ModelProbe {
    private static void check(boolean ok,String msg) {if(!ok)throw new AssertionError(msg);}
    static void run(Instrumentation owner, String action, StringBuilder report) throws Exception {
        Context app=owner.getTargetContext();
        ModelLibrary lib=new ModelLibrary(app);
        long t=SystemClock.elapsedRealtime();
        // Keep synthetic cards away from the installed app even if the test process dies.
        boolean prepare=action.equals("prepare");
        if (action.startsWith("cards") || action.equals("dual") || prepare) {
            File privateRoot=new File(app.getCacheDir(),"model-probe");
            purge(privateRoot);
            if(!privateRoot.isDirectory() && !privateRoot.mkdirs()) throw new IOException("test directory");
            Map<String,?> snapshot=lib.prefs.getAll();
            class ProbeContext extends ContextWrapper {
                ProbeContext() { super(app); }
                @Override public Context getApplicationContext() { return this; }
                @Override public File getNoBackupFilesDir() { return privateRoot; }
                @Override public File getCacheDir() { return privateRoot; }
                @Override public SharedPreferences getSharedPreferences(String name,int mode) {
                    return getBaseContext().getSharedPreferences("model-probe-"+name,mode);
                }
            }
            class LegacyContext extends ProbeContext implements ModelLibrary.CustomCardProbe {}
            Context isolated=prepare || action.equals("dual") ? new ProbeContext() : new LegacyContext();
            ModelLibrary local=new ModelLibrary(isolated);
            try {
                check(local.prefs.edit().clear().commit(),"test setup");
                if (prepare) {
                    check(ModelFiles.prepareOnce(local),"first launch did not schedule preparation");
                    check(!ModelFiles.prepareOnce(local),"duplicate startup job");
                    ModelFiles.IO.submit(()->{}).get(180,TimeUnit.SECONDS);
                    ModelLibrary reopened=new ModelLibrary(isolated);
                    check(reopened.prepared() && ModelFiles.running==null,"prepare failed: "+ModelFiles.progress);
                    check(reopened.dual() && ModelLibrary.OFF.equals(reopened.selected(ModelLibrary.FIX)),"preparation changed defaults");
                    for (int i=0;i<local.parts(ModelLibrary.ASR).length();i++) {
                        File part=local.file(ModelLibrary.ASR,ModelLibrary.DEFAULT,i);
                        check(part.isFile() && part.length()==local.parts(ModelLibrary.ASR).getJSONObject(i).getLong("size"),"missing ASR part");
                    }
                    for (String file:new String[]{"model.int8.onnx","tokens.txt"})
                        check(new File(local.dir(ModelLibrary.ASR,ModelLibrary.SENSE),file).length()>0,"missing SenseVoice part");
                    check(local.ready(ModelLibrary.FIX,ModelLibrary.DEFAULT),"missing Qwen");
                    check(!ModelFiles.prepareOnce(reopened),"repeated extraction");
                    local.remove(ModelLibrary.FIX,ModelLibrary.DEFAULT);
                    check(!reopened.prepareCorrection() && !ModelFiles.prepareOnce(reopened),"removed Qwen restored");
                    check(local.prefs.edit().clear().commit(),"legacy setup");
                    local.select(ModelLibrary.ASR,ModelLibrary.SENSE);
                    local.select(ModelLibrary.FIX,ModelLibrary.OFF);
                    check(ModelFiles.prepareOnce(reopened),"legacy preparation");
                    ModelFiles.IO.submit(()->{}).get(180,TimeUnit.SECONDS);
                    check(local.prepared() && !local.ready(ModelLibrary.FIX,ModelLibrary.DEFAULT),"restored disabled Qwen");
                    check(ModelLibrary.SENSE.equals(local.selected(ModelLibrary.ASR)) && !local.dual(),"lost explicit ASR");
                    report.append(" PREPARE_OFFLINE_OK");
                } else if (action.equals("dual")) {
                    check(local.dual() && ModelLibrary.OFF.equals(local.selected(ModelLibrary.FIX)),"new defaults");
                    check(local.prefs.edit().putString(ModelLibrary.ASR,ModelLibrary.DEFAULT).commit(),"old preferences");
                    check(new ModelLibrary(isolated).dual(),"old default did not adopt dual");
                    local.select(ModelLibrary.ASR,ModelLibrary.DEFAULT);
                    local.select(ModelLibrary.FIX,ModelLibrary.OFF);
                    check(!new ModelLibrary(isolated).dual(),"explicit single lost");
                    local.selectDual();
                    check(new ModelLibrary(isolated).dual(),"dual lost");
                    report.append(" DUAL_DEFAULT_OK");
                    String hidden=ModelLibrary.fresh();
                    local.save(hidden,new JSONObject().put("endpoint","https://example.invalid/v1"));
                    check(local.prefs.edit().putString(ModelLibrary.ASR,hidden).putString(ModelLibrary.FIX,hidden).commit(),"legacy preferences");
                    ModelLibrary visible=new ModelLibrary(isolated);
                    check(ModelLibrary.DEFAULT.equals(visible.selected(ModelLibrary.ASR)) && ModelLibrary.OFF.equals(visible.selected(ModelLibrary.FIX)),"hidden card reactivated");
                    check(!visible.remote(ModelLibrary.ASR) && !visible.remote(ModelLibrary.FIX) && !visible.ids(ModelLibrary.ASR).contains(hidden)
                            && !visible.ids(ModelLibrary.FIX).contains(hidden) && visible.get(hidden).has("endpoint"),"hidden card leaked or removed");
                    report.append(" BUILTIN_ONLY_OK");
                    local.select(ModelLibrary.ASR,ModelLibrary.SENSE);
                    for (boolean dual:new boolean[]{false,true}) {
                        if (dual) local.selectDual();
                        check(new ModelLibrary(isolated).dual()==dual,"selection lost");
                        try (Engines engines=new Engines(isolated); InputStream in=owner.getContext().getAssets().open("fixture.pcm")) {
                            byte[] bytes=new byte[640]; short[] frame=new short[320]; boolean live=false;
                            for (int n;(n=in.read(bytes))!=-1;) {
                                for(int i=0;i<n/2;i++) frame[i]=(short)((bytes[2*i]&255)|(bytes[2*i+1]<<8));
                                if (!engines.accept(frame,n/2,false).isEmpty()) live=true;
                            }
                            String text=engines.accept(frame,0,true);
                            check(live==dual && !engines.secondaryFailed && text.contains("你好") && text.contains("语音"),"dual ASR");
                            report.append(dual ? " DUAL_LIVE_OK" : " SENSE_OFFLINE_OK");
                        }
                    }
                } else cards(isolated,local,action,report);
            } finally {
                try { check(local.prefs.edit().clear().commit(),"test cleanup"); }
                finally { purge(privateRoot); }
            }
            check(lib.prefs.getAll().equals(snapshot),"test changed app cards");
            report.append(" ISOLATED PASS");return;
        }
        if (action.startsWith("transfer")) {
            String address=action.substring("transfer".length());
            if (!address.matches("[0-9]{4,5}")) throw new IllegalArgumentException();
            String root="http://127.0.0.1:"+address+"/";
            for (String kind:new String[]{ModelLibrary.ASR,ModelLibrary.FIX}) {
                JSONObject spec=lib.spec(kind);
                JSONArray parts=lib.parts(kind);
                for (int i=0;i<parts.length();i++) {
                    JSONObject f=parts.getJSONObject(i);
                    f.put("urls",new JSONArray().put(root+f.getString("name")));
                }
                new ModelFiles(lib,kind).install(spec.getString("title"),"",null,true);
                check(lib.ready(kind,ModelLibrary.DEFAULT),"model not ready");
                report.append(kind.equals(ModelLibrary.ASR)?" ASR_DOWNLOADED":" GGUF_DOWNLOADED");
            }
            report.append(" TIME_MS=").append(SystemClock.elapsedRealtime()-t).append(" PASS"); return;
        }
        if (action.equals("persist")) {
            check(ModelLibrary.DEFAULT.equals(lib.selected(ModelLibrary.FIX)),"correction selection lost");report.append(" PERSIST PASS");return;
        }
        if (action.equals("verify")) {
            check(lib.ready(ModelLibrary.FIX,ModelLibrary.DEFAULT),"GGUF not installed");
            check(ModelLibrary.DEFAULT.equals(lib.selected(ModelLibrary.ASR)) && ModelLibrary.DEFAULT.equals(lib.selected(ModelLibrary.FIX)),"select both local defaults before the test");
            String asr=lib.selected(ModelLibrary.ASR), llm=lib.selected(ModelLibrary.FIX);
            check(ModelLibrary.DEFAULT.equals(asr) && ModelLibrary.DEFAULT.equals(llm),"select both verified defaults first");
            check(lib.ready(ModelLibrary.FIX,llm),"missing fix weights");
            try (Engines pair=new Engines(app)) {
                report.append(" LOAD_MS=").append(SystemClock.elapsedRealtime()-t);
                check(!pair.fallback,"local correction unavailable");
                String input="他门明天因该来开会。";
                t=SystemClock.elapsedRealtime();
                String fix=pair.finish(input);
                report.append(" FIX_MS=").append(SystemClock.elapsedRealtime()-t).append(" FIXTURE=").append(fix);
                boolean corrected=!pair.fallback && fix.equals("他们明天应该来开会。");
                String plain="今天天气真好我们去公园散步吧";
                String polished=pair.finish(plain);
                report.append(" OPEN_FIX=").append(polished).append(" OPEN_FALLBACK=").append(pair.fallback);
                try (InputStream stream=owner.getContext().getAssets().open("fixture.pcm")) {
                    byte[] pcm=new byte[640];short[] samples=new short[320]; String phrase="";
                    for (int n;(n=stream.read(pcm))!=-1;) {
                        for (int j=0;j<n/2;++j) samples[j]=(short)((pcm[2*j]&255)|(pcm[2*j+1]<<8));
                        String next=pair.accept(samples,n/2,false);if(!next.isEmpty()) phrase=next;
                    }
                    String last=pair.accept(new short[0],0,true);if (!last.isEmpty()) phrase=last;
                    pair.reset();
                    check(phrase.contains("你好") && phrase.contains("语音"),"recognizer output missing");
                    report.append(" ASR_OK");
                    t=SystemClock.elapsedRealtime();
                    String result=pair.finish(phrase);
                    report.append(" BOTH_MS=").append(SystemClock.elapsedRealtime()-t).append(" FALLBACK=").append(pair.fallback);
                    check(pair.attempts==3 && result.contains("语音") && result.contains("你好"),"result damaged");
                    final String insertion=result;
                    owner.runOnMainSync(()->{
                        android.widget.EditText box=new android.widget.EditText(app); box.setText("甲乙");box.setSelection(1);
                        android.view.inputmethod.InputConnection conn=box.onCreateInputConnection(new android.view.inputmethod.EditorInfo());
                        EditorSession.start(v->conn.commitText(v,1),Editors::lost,1,1,false);
                        EditorSession dest=EditorSession.begin();
                        check(dest!=null && dest.send(insertion) && !dest.send(insertion),"duplicate submit");
                        check(box.getText().toString().equals("甲"+insertion+"乙"),"caret mismatch");
                        dest.cancel();EditorSession.start(null,Editors::lost);
                    });
                    report.append(" INPUT_ONCE");
                    check(corrected,"correction did not match expected phrase");
                }
            }
            check(Proofread.choose("明天10点不去","明天12点去").equals("明天10点不去"),"unsafe edit");
            check(Proofread.choose("你好"," ").equals("你好"),"empty fallback");
            lib.select(ModelLibrary.FIX,ModelLibrary.OFF);
            try (Engines single=new Engines(app)) { check(single.finish("原文").equals("原文") && single.attempts==0,"disable"); }
            finally {lib.select(ModelLibrary.FIX,llm);}
            report.append(" OFF_OK PASS"); return;
        }
        throw new IllegalArgumentException("unknown test");
    }

    private static void purge(File folder) throws IOException {
        File[] staged=folder.listFiles();
        if (staged!=null) for (File item:staged) purge(item);
        if (folder.exists() && !folder.delete()) throw new IOException("test cache cleanup");
    }

    private static void cards(Context app, ModelLibrary lib, String action, StringBuilder report) throws Exception {
        String port=action.substring(5);check(port.matches("[0-9]{4,5}"),"port");
        String base="http://127.0.0.1:"+port;
        String voice=ModelLibrary.fresh(), proof=ModelLibrary.fresh();
        try { ModelNetwork.validate("http://insecure.invalid/file"); throw new AssertionError("cleartext enabled"); } catch(IOException expected){}
        String token="instrumentation-only"; String auth=ServiceKey.seal(base+"/v1",token);
        check(!auth.contains(token) && token.equals(ServiceKey.unseal(base+"/v1",auth)),"credential protection");
        for (String k:new String[]{ModelLibrary.ASR,ModelLibrary.FIX}) {
            String id=k.equals(ModelLibrary.ASR)?voice:proof;
            lib.save(id,new JSONObject().put("name","fixture").put("kind",k).put("model","fixture").put("credential",auth).put("endpoint",base+"/v1"));
            lib.select(k,id);
        }
        try (Engines pair=new Engines(app)) {
            String words=pair.accept(new short[320],320,true);
            check(words.equals("今天天气真好"),"speech service");
            check(pair.finish(words).equals("今天天气真好。") && !pair.fallback,"text service");
            check(pair.finish("保留数字 123").equals("保留数字 123") && pair.fallback,"service fallback");
            report.append(" SPEECH_API FIX_API FALLBACK");
        }
        lib.select(ModelLibrary.ASR,ModelLibrary.DEFAULT); lib.select(ModelLibrary.FIX,ModelLibrary.OFF);
        ModelFiles bad=new ModelFiles(lib,ModelLibrary.FIX);
        try { bad.install("broken",base+"/bad",null,false); throw new AssertionError("accepted invalid GGUF"); }catch(IOException expected){}
        check(ModelLibrary.OFF.equals(lib.selected(ModelLibrary.FIX)),"bad import clobbered fix");
        ModelFiles cancelled=new ModelFiles(lib,ModelLibrary.ASR); cancelled.cancel();
        try {cancelled.install("aborted",base+"/asr.zip",null,false); throw new AssertionError("cancelled transfer installed"); }catch(IOException expected){}
        check(ModelLibrary.DEFAULT.equals(lib.selected(ModelLibrary.ASR)),"cancelled transfer selected");
        String extra;
        File zip=new File(app.getCacheDir(),"probe-"+port+".zip");
        try {
            java.net.HttpURLConnection conn=ModelNetwork.download(base+"/asr.zip");
            try (InputStream in=conn.getInputStream();OutputStream out=new FileOutputStream(zip)) {
                byte[] bytes=new byte[131072]; for (int n;(n=in.read(bytes))!=-1;)out.write(bytes,0,n);
            } finally { conn.disconnect(); }
            extra=new ModelFiles(lib,ModelLibrary.ASR).install("fixture", "",android.net.Uri.fromFile(zip),false);
        } finally {zip.delete();}
        check(extra.equals(lib.selected(ModelLibrary.ASR)) && lib.get(extra).getJSONObject("hashes").length()==4,"ZIP selection");
        report.append(" LOCAL_IMPORT ZIP_OK CANCEL_OK CORRUPT_REJECTED");
        check(lib.ready(ModelLibrary.ASR,extra),"test import missing");
        report.append(" TEST_CARDS_OK");
    }
}
