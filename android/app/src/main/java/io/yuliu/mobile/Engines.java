package io.yuliu.mobile;

import android.content.Context;
import java.io.*;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;

/** One fixed selection per standby. The optional second recognizer owns its own worker. */
final class Engines implements AutoCloseable {
    private Recognizer offline;
    private SenseSegments sense;
    private String partial="";
    volatile boolean secondaryFailed;
    private LocalCorrection fix;
    private RemoteInference remoteSpeech, remoteFix;
    private ByteArrayOutputStream audio;
    private final String organizingPrompt, translationTarget;
    final boolean correctionRequested;
    volatile boolean fallback;
    volatile int attempts, segments;
    private final ExecutorService corrections=Executors.newSingleThreadExecutor(r->new Thread(r,"dictation-correction"));
    private StreamCorrection stream;
    Engines(Context c) throws Exception { this(c,stage -> {}); }
    Engines(Context c,java.util.function.Consumer<String> progress) throws Exception {
        ModelLibrary lib=new ModelLibrary(c);
        String speech=lib.selected(ModelLibrary.ASR), fixId=lib.selected(ModelLibrary.FIX);
        correctionRequested=!ModelLibrary.OFF.equals(fixId);
        translationTarget=correctionRequested ? lib.translationTarget(fixId) : "";
        organizingPrompt=correctionRequested && translationTarget.isEmpty() ? lib.cleanupFor(fixId) : "";
        if (ModelLibrary.SENSE.equals(speech)) {
            progress.accept("正在校验并加载五语识别模型，首次使用会自动解压…");
            loadSense(c,lib);
        } else if (lib.remote(ModelLibrary.ASR)) {
            remoteSpeech=new RemoteInference(lib.get(speech)); audio=new ByteArrayOutputStream();
        } else if (speech.equals(ModelLibrary.DEFAULT)) {
            progress.accept("正在校验并加载内置识别模型，首次使用会自动解压…");
            offline=new Recognizer(c.getAssets(),lib.dir(ModelLibrary.ASR,speech));
            if (lib.dual()) {
                progress.accept("实时识别已加载，正在准备五语复核…");
                try { loadSense(c,lib); }
                catch (Exception | LinkageError unavailable) { secondaryFailed=true; }
            }
        } else offline=new Recognizer(lib.dir(ModelLibrary.ASR,speech));
        if (correctionRequested) {
            progress.accept("识别已加载，正在准备修正模型…");
            try {
                if (lib.remote(ModelLibrary.FIX)) remoteFix=new RemoteInference(lib.get(fixId));
                else {
                    File model=lib.file(ModelLibrary.FIX,fixId,0);
                    String digest=ModelLibrary.DEFAULT.equals(fixId) ? lib.parts(ModelLibrary.FIX).getJSONObject(0).getString("sha256")
                            : lib.get(fixId).getJSONObject("hashes").getString(model.getName());
                    if (!model.isFile() || !Recognizer.valid(model,digest,new byte[262144])) throw new IOException("修正文件未通过校验");
                    fix=new LocalCorrection(model,!organizingPrompt.isEmpty() || !translationTarget.isEmpty());
                }
            } catch (Exception | LinkageError unavailable) { fallback=true; }
        }
    }
    private void loadSense(Context c,ModelLibrary lib) throws Exception {
        SenseVoice model=new SenseVoice(c.getAssets(),lib.dir(ModelLibrary.ASR,ModelLibrary.SENSE));
        sense=new SenseSegments(model::recognize,model::close);
    }

    String accept(short[] samples,int count,boolean last) throws Exception {
        if (sense!=null) sense.append(samples,count,last);
        if (offline!=null) {
            String text=offline.accept(samples,count,last);
            if (!text.isEmpty()) partial=text;
            if (!last || sense==null) return text;
        }
        if (sense!=null) {
            if (!last) return "";
            try {
                String second=sense.finish();
                if (offline==null) return second;
                secondaryFailed=false;
                return choose(second);
            } catch (Exception failure) {
                if (offline==null) throw failure;
                secondaryFailed=true;
                return partial;
            }
        }
        if (audio.size()+count*2>4000000) throw new IOException("超过语音长度限制");
        for (int i=0;i<count;++i) { audio.write(samples[i]); audio.write(samples[i]>>>8); }
        if (!last || audio.size()==0) return "";
        String transcript=remoteSpeech.recognize(audio.toByteArray());
        if (transcript.length()>8192) throw new IOException("结果过长");
        return transcript;
    }

    String sensePreview() throws Exception {
        return offline==null && sense!=null ? sense.preview() : "";
    }

    private String choose(String second) {
        String first=partial;
        if (fix==null || stream!=null && stream.busy()) return CandidateChoice.choose(first,second,null);
        // The optional judge shares the same llama context. Never race inference or release.
        Future<String> vote=corrections.submit(()->CandidateChoice.choose(first,second,fix::compare));
        try { return vote.get(2600,TimeUnit.MILLISECONDS); }
        catch (Exception unavailable) { vote.cancel(true); return first; }
    }

    private String correct(String text) throws Exception {
        segments++;
        String source=translationTarget.isEmpty() ? text : Proofread.translationSource(text);
        String output=fix!=null ? fix.infer(source,organizingPrompt,translationTarget)
                : remoteFix.correct(source,organizingPrompt,translationTarget);
        String clean=translationTarget.isEmpty() ? Proofread.choose(source,output,organizingPrompt)
                : Proofread.chooseTranslation(source,output);
        if (output.isEmpty() || clean.equals(source) && !output.trim().equals(source)) return null;
        return clean.equals(source) ? text : clean;
    }

    private StreamCorrection stream() {
        if (stream==null) stream=new StreamCorrection(corrections,this::correct,!translationTarget.isEmpty());
        return stream;
    }

    String preview(String text,long nowMs) {
        return fix==null && remoteFix==null ? text : stream().preview(text,nowMs);
    }

    String finish(String text) { return finish(text,()->false,s->{}); }

    String finish(String text,BooleanSupplier cancelled,Consumer<String> preview) {
        if (!correctionRequested || text.trim().isEmpty()) return text;
        attempts++;
        if (fix==null && remoteFix==null) return text;
        try {
            boolean basic=translationTarget.isEmpty() && organizingPrompt.isEmpty();
            String result=stream().finish(text,cancelled,preview,basic ? 2200 : 0);
            fallback=stream.fallback;
            return result;
        } finally { clearStream(); }
    }

    private void clearStream() {
        if (stream!=null) stream.cancel();
        stream=null;
    }

    void reset() {
        clearStream();
        partial="";
        if (sense!=null) sense.reset();
        if (offline!=null) offline.reset();
        if (audio!=null) audio=new ByteArrayOutputStream();
    }
    public void close() {
        if (sense!=null) sense.close();
        clearStream();
        if (fix!=null) corrections.execute(fix::close);
        corrections.shutdown();
        if (offline!=null) offline.close();
        audio=null;
    }
}
