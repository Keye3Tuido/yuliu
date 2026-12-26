package io.yuliu.mobile;

import android.content.Context;
import java.io.*;
import java.security.*;
import org.json.*;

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
    volatile int attempts;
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
                return CandidateChoice.choose(partial,second,fix==null ? null : fix::compare);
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
    String finish(String text) {
        if (!correctionRequested || text.trim().isEmpty()) return text;
        attempts++; fallback=true;
        try {
            String output=fix!=null ? fix.infer(text,organizingPrompt,translationTarget)
                    : remoteFix!=null ? remoteFix.correct(text,organizingPrompt,translationTarget) : "";
            String clean=translationTarget.isEmpty() ? Proofread.choose(text,output,organizingPrompt)
                    : Proofread.chooseTranslation(text,output);
            fallback=output.isEmpty() || clean.equals(text) && !output.trim().equals(text);
            return clean;
        } catch (Exception | LinkageError bad) { return text; }
    }
    void reset() {
        partial="";
        if (sense!=null) sense.reset();
        if (offline!=null) offline.reset();
        if (audio!=null) audio=new ByteArrayOutputStream();
    }
    public void close() {
        if (sense!=null) sense.close();
        if (fix!=null) fix.close();
        if (offline!=null) offline.close();
        audio=null;
    }
}
