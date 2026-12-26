package io.yuliu.mobile;

import android.content.Context;
import java.io.*;
import java.security.*;
import org.json.*;

/** One immutable pair per standby session. A failed correction always preserves the transcript. */
final class Engines implements AutoCloseable {
    private Recognizer offline;
    private LocalCorrection fix;
    private RemoteInference remoteSpeech, remoteFix;
    private ByteArrayOutputStream audio;
    final boolean correctionRequested;
    volatile boolean fallback;
    volatile int attempts;
    Engines(Context c) throws Exception {
        ModelLibrary lib=new ModelLibrary(c);
        String speech=lib.selected(ModelLibrary.ASR), fixId=lib.selected(ModelLibrary.FIX);
        correctionRequested=!ModelLibrary.OFF.equals(fixId);
        if (lib.remote(ModelLibrary.ASR)) {
            remoteSpeech=new RemoteInference(lib.get(speech)); audio=new ByteArrayOutputStream();
        } else if (speech.equals(ModelLibrary.DEFAULT)) {
            offline=new Recognizer(c.getAssets(),lib.dir(ModelLibrary.ASR,speech));
        } else offline=new Recognizer(lib.dir(ModelLibrary.ASR,speech));
        if (correctionRequested) {
            try {
                if (lib.remote(ModelLibrary.FIX)) remoteFix=new RemoteInference(lib.get(fixId));
                else {
                    File model=lib.file(ModelLibrary.FIX,fixId,0);
                    String digest=ModelLibrary.DEFAULT.equals(fixId) ? lib.parts(ModelLibrary.FIX).getJSONObject(0).getString("sha256")
                            : lib.get(fixId).getJSONObject("hashes").getString(model.getName());
                    if (!model.isFile() || !Recognizer.valid(model,digest,new byte[262144])) throw new IOException("修正文件未通过校验");
                    fix=new LocalCorrection(model);
                }
            } catch (Exception | LinkageError unavailable) { fallback=true; }
        }
    }
    String accept(short[] samples,int count,boolean last) throws Exception {
        if (offline!=null) return offline.accept(samples,count,last);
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
            String output=fix!=null ? fix.infer(text) : remoteFix!=null ? remoteFix.correct(text) : "";
            String clean=Proofread.choose(text,output);
            fallback=output.isEmpty() || clean.equals(text) && !output.trim().equals(text);
            return clean;
        } catch (Exception | LinkageError bad) { return text; }
    }
    void reset(){ if (offline!=null) offline.reset(); if (audio!=null) audio=new ByteArrayOutputStream(); }
    public void close(){ if(fix!=null)fix.close(); if(offline!=null)offline.close(); audio=null; }
}
