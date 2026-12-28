package io.yuliu.mobile;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.lang.reflect.Field;
import java.nio.*;
import java.util.Arrays;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;

/** Separate signed instrumentation; no fixture or control endpoint ships in the app. */
public final class Smoke extends Instrumentation {
    private Context target;
    private Activity page;
    private DictationService service;
    private final StringBuilder report = new StringBuilder();
    private CountDownLatch allowCapture;

    private String probe="";
    public void onCreate(Bundle extras) { super.onCreate(extras); probe=extras==null?"":extras.getString("models",""); android.util.Log.i("YuliuSmoke","onCreate probe="+probe); start(); }
    private static Object field(Object obj, String key) {
        try { Field f=obj.getClass().getDeclaredField(key);f.setAccessible(true);return f.get(obj); }
        catch (ReflectiveOperationException e) { throw new AssertionError(e); }
    }
    private static void require(boolean b, String hint) {if(!b) throw new AssertionError(hint);}
    private void until(String name, long timeout, BooleanSupplier check) {
        long deadline=SystemClock.elapsedRealtime()+timeout;
        boolean[] ok={false};
        do {
            runOnMainSync(()->ok[0]=check.getAsBoolean());
            if(ok[0])return;
            SystemClock.sleep(40);
        } while(SystemClock.elapsedRealtime()<deadline);
        throw new AssertionError(name+": "+DictationService.status);
    }
    private long touchStart;
    private void touch(int action,long ms) {
        touch(action,ms,20f);
    }
    private void touch(int action,long ms,float x) {
        runOnMainSync(()->{
            ImageView v=(ImageView)field(field(service,"pad"),"key");
            require(v.isShown() && v.isAttachedToWindow(),"no overlay");
            if (action==MotionEvent.ACTION_DOWN) touchStart=ms;
            MotionEvent event=MotionEvent.obtain(touchStart,ms,action,x,20f,0);
            try {require(v.dispatchTouchEvent(event),"not handled");}finally{event.recycle();}
        });
    }
    private boolean hasEditor() {
        try {Field f=EditorSession.class.getDeclaredField("focused");f.setAccessible(true);return f.get(null)!=null;}
        catch (ReflectiveOperationException e){throw new AssertionError(e);}
    }
    // Opt-in speaker -> microphone test. No injected frames, simulated editor, transcripts or files on output.
    private void acoustic(boolean systemInput) throws Exception {
        EditText[] probeField=new EditText[1];
        runOnMainSync(()->{
            EditText box=new EditText(target);box.setId(View.generateViewId());
            box.setText("甲乙");box.setSelection(1);box.setSaveEnabled(false);
            box.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
            box.setShowSoftInputOnFocus(false);box.setHint("本次只测合成语音");
            page.setContentView(box);probeField[0]=box;box.requestFocus();
        });
        EditText box=probeField[0];
        if (!systemInput) runOnMainSync(()->{
            android.view.inputmethod.InputConnection link=box.onCreateInputConnection(new android.view.inputmethod.EditorInfo());
            // This isolated writer has no selection callbacks. Reject composition explicitly
            // so only a final insert at the initial known caret is allowed.
            EditorSession.start(link==null ? null : s->page.hasWindowFocus() && box.hasFocus()
                    && box.getSelectionStart()==1 && box.getSelectionEnd()==1 && link.commitText(s,1),
                    Editors::lost,1,1,true);
        });
        until("no system editor",6000,()->page.hasWindowFocus() && box.hasFocus() && box.isAttachedToWindow()
            && field(service,"current")==null && hasEditor());
        report.append(systemInput?" SYSTEM_EDITOR":" ISOLATED_EDITOR");
        byte[] sound;
        try (InputStream in=getContext().getAssets().open("fixture.pcm")){sound=in.readAllBytes();}
        require(sound.length>64000 && sound.length<320000,"unexpected speech duration");
        Engines loaded=(Engines)field(service,"model");
        require(loaded.correctionRequested && !loaded.fallback,"GGUF not ready");
        int duration=sound.length/32;
        byte[] padded=new byte[sound.length+22400];
        System.arraycopy(sound,0,padded,22400,sound.length);
        long stopAt;
        AudioTrack track=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setBufferSizeInBytes(padded.length).setTransferMode(AudioTrack.MODE_STATIC).build();
        try {
            require(track.write(padded,0,padded.length)==padded.length,"audio staging");
            require(target.getSystemService(AudioManager.class).getStreamVolume(AudioManager.STREAM_MUSIC)>0,"media muted");
            until("focus moved",500,()->page.hasWindowFocus() && box.hasFocus() && box.getSelectionStart()==1);
            long down=SystemClock.uptimeMillis();touch(MotionEvent.ACTION_DOWN,down);
            try {
                until("microphone start",3200,()->DictationService.status.equals("正在听写") && box.hasFocus() && page.hasWindowFocus());
                report.append(" MIC_READY_MS=").append(SystemClock.uptimeMillis()-down);
                // Give the microphone time to settle before starting the padded sample.
                SystemClock.sleep(210);
                track.play();long end=SystemClock.elapsedRealtime()+padded.length/32+1800;
                while(track.getPlaybackHeadPosition()<padded.length/2 && SystemClock.elapsedRealtime()<end){
                    AudioDeviceInfo route=track.getRoutedDevice();
                    if(route!=null) require(route.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER,"not using the speaker");
                    until("editor lost",100,()->page.hasWindowFocus() && box.hasFocus() && box.getText().toString().startsWith("甲") && box.getText().toString().endsWith("乙"));
                    SystemClock.sleep(80);
                }
                require(track.getPlaybackHeadPosition()>=padded.length/2,"incomplete playback");
                report.append(" PLAYED_MS=").append(duration);SystemClock.sleep(470);
                stopAt=SystemClock.elapsedRealtime();touch(MotionEvent.ACTION_UP,SystemClock.uptimeMillis());
            } catch(Throwable e){touch(MotionEvent.ACTION_CANCEL,SystemClock.uptimeMillis());throw e;}
        } finally { track.release(); }
        until("completion",36000,()->field(service,"current")==null);
        until("editor insertion",3200,()->probeField[0].getText().length()>2);
        SystemClock.sleep(160);
        final Throwable[] failed=new Throwable[1];
        runOnMainSync(()->{ try{
            String text=box.getText().toString();
            boolean greeting=text.contains("你好"), speech=text.contains("语音"), writing=text.contains("文字");
            report.append(" DICTATED_CHARS=").append(text.length()-2).append(" GREETING=").append(greeting).append(" SPEECH=").append(speech).append(" TEXT=").append(writing)
                    .append(" ATTEMPTS=").append(loaded.attempts).append(" FALLBACK=").append(loaded.fallback);
            require(text.startsWith("甲") && text.endsWith("乙") && box.getSelectionStart()==text.length()-1 && box.getSelectionEnd()==text.length()-1,"caret moved");
            require(greeting && speech && writing && text.indexOf("你好")==text.lastIndexOf("你好"),"test keywords missing or repeated");
            require(loaded.attempts==1 && !loaded.fallback,"correction failed or repeated");
        }catch (Throwable failure){failed[0]=failure;}});
        if (failed[0]!=null) throw new AssertionError(failed[0]);
        report.append(" SUBMIT_MS=").append(SystemClock.elapsedRealtime()-stopAt).append(systemInput?" MIC_DIRECT_OK":" MIC_EDITOR_OK");
    }
    private void verifyMicTimingOnly(){
        int size=AudioRecord.getMinBufferSize(16000,16,2);
        AudioRecord mic=new AudioRecord(MediaRecorder.AudioSource.MIC,16000,16,2,Math.max(6400,size*2));
        short[] sample=new short[320];
        try {
            long t=SystemClock.elapsedRealtime();mic.startRecording();
            int got=mic.read(sample,0,320);
            Arrays.fill(sample,(short)0);
            require(got==320,"mic unavailable");
            report.append(" MIC_20MS=").append(SystemClock.elapsedRealtime()-t);
        }finally{Arrays.fill(sample,(short)0);mic.release();}
    }
    private void synthetic(boolean hold, boolean abort) throws Exception {
        // Block the real capture executor before DOWN. Only release after STOP has set the stop flag.
        CountDownLatch started=new CountDownLatch(1);
        allowCapture=new CountDownLatch(1);
        CountDownLatch gate=allowCapture;
        ((ExecutorService)field(service,"mic")).execute(()->{
            started.countDown();try {gate.await(25,TimeUnit.SECONDS);} catch(InterruptedException e){Thread.currentThread().interrupt();}
        });
        require(started.await(2,TimeUnit.SECONDS),"cannot guard microphone");
        // Only the test APK owns this editor. Never submit test speech to another application.
        EditText[] destination = new EditText[1];
        runOnMainSync(() -> {
            EditText view = new EditText(target);
            view.setText("甲乙"); view.setSelection(1); destination[0] = view;
            android.view.inputmethod.InputConnection c = view.onCreateInputConnection(new android.view.inputmethod.EditorInfo());
            require(c != null, "no test connection");
            EditorSession[] focused=new EditorSession[1];
            focused[0]=EditorSession.start(new EditorSession.Writer() {
                public boolean submit(String text) { return c.commitText(text,1); }
                public boolean compose(String text) {
                    int before=view.getSelectionEnd();
                    if (!c.setComposingText(text,1)) return false;
                    int end=view.getSelectionEnd();
                    focused[0].selection(before,before,end,end,1,end);
                    return true;
                }
            }, Editors::lost,1,1,true);
        });
        long t=SystemClock.uptimeMillis();
        if (!hold) {
            touch(MotionEvent.ACTION_DOWN,t);
            touch(MotionEvent.ACTION_MOVE,t+25,-140f);
            touch(MotionEvent.ACTION_UP,t+50,-140f);
            require(field(service,"current")==null && !service.listening(),"drag opened microphone");
            t=SystemClock.uptimeMillis();
        }
        touch(MotionEvent.ACTION_DOWN,t);
        if(!hold)touch(MotionEvent.ACTION_UP,t+40);
        until("tap or hold did not start",2200,()->field(service,"current")!=null);
        if (hold) {
            touch(MotionEvent.ACTION_MOVE,SystemClock.uptimeMillis(),155f);
            require(service.listening(),"moving after hold canceled recording");
        }
        Utterance u=(Utterance)field(service,"current");
        require(u!=null,"mic session not ready");
        @SuppressWarnings("unchecked") BlockingQueue<short[]> samples=(BlockingQueue<short[]>)field(u,"pending");
        int count=0;
        try(InputStream in=getContext().getAssets().open("fixture.pcm")){
            byte[] bytes=new byte[640];int size;
            while((size=in.read(bytes))>0){
                short[] frame=new short[size/2];
                ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(frame);
                require(samples.offer(frame,4,TimeUnit.SECONDS),"decoder stalled");
                count+=frame.length;
                if(abort && count>=32000)break;
            }
        }
        if (!abort) {
            until("no streaming text before release",6000,()->destination[0].length()>2);
            report.append(" LIVE_OK");
        }
        if(abort) touch(MotionEvent.ACTION_CANCEL,t+1000);
        else if(hold)touch(MotionEvent.ACTION_UP,t+4100);
        else {touch(MotionEvent.ACTION_DOWN,t+5100);touch(MotionEvent.ACTION_UP,t+5140);}
        require((boolean)field(u,"stop"),"unexpected live microphone");
        gate.countDown();
        until("finish",12000,()->field(service,"current")==null);
        String text=destination[0].getText().toString();
        runOnMainSync(()->EditorSession.start(null, Editors::lost));
        if(abort){require(text.equals("甲乙"),"cancel wrote text");report.append(" CANCEL_OK");return;}
        require(text.startsWith("甲") && text.endsWith("乙") && text.indexOf("你好")==text.lastIndexOf("你好"),
                "expected one insertion at caret");
        require(text.contains("你好")&&text.contains("语音")&&text.contains("文字"),"bad synthetic text: "+text);
        report.append(hold?" HOLD_OK":" TAP_OK");
    }

    /** No sound: inject the fixture PCM into the live service and verify clipboard fallback. */
    private void verifyClipboardFallback() throws Exception {
        require(Build.VERSION.SDK_INT>=33,"clipboard fallback requires API 33+");
        require(!DirectInput.connected && service.clipboardMode(),"accessibility unexpectedly connected");
        require(!hasEditor(),"unexpected editor session");
        CountDownLatch started=new CountDownLatch(1);
        allowCapture=new CountDownLatch(1);
        CountDownLatch gate=allowCapture;
        ((ExecutorService)field(service,"mic")).execute(()->{
            started.countDown();
            try {gate.await(25,TimeUnit.SECONDS);} catch (InterruptedException e){Thread.currentThread().interrupt();}
        });
        require(started.await(2,TimeUnit.SECONDS),"cannot guard microphone");
        long t=SystemClock.uptimeMillis();
        touch(MotionEvent.ACTION_DOWN,t);
        touch(MotionEvent.ACTION_UP,t+40);
        until("clipboard dictation did not start",2200,()->field(service,"current")!=null);
        require((boolean)field(service,"clipboardUtterance"),"not in clipboard mode");
        Utterance u=(Utterance)field(service,"current");
        @SuppressWarnings("unchecked") BlockingQueue<short[]> samples=(BlockingQueue<short[]>)field(u,"pending");
        try(InputStream in=getContext().getAssets().open("fixture.pcm")){
            byte[] bytes=new byte[640];int size;
            while((size=in.read(bytes))>0){
                short[] frame=new short[size/2];
                ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(frame);
                require(samples.offer(frame,4,TimeUnit.SECONDS),"decoder stalled");
            }
        }
        until("clipboard preview",6000,()->field(service,"caption")!=null);
        touch(MotionEvent.ACTION_DOWN,t+5100);
        touch(MotionEvent.ACTION_UP,t+5140);
        require((boolean)field(u,"stop"),"unexpected live microphone");
        gate.countDown();
        until("finish",12000,()->field(service,"current")==null);
        require("内容已录入剪贴板".equals(DictationService.status),"status="+DictationService.status);
        final String[] clip=new String[1];
        runOnMainSync(()->{
            ClipboardManager manager=(ClipboardManager)target.getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData data=manager==null?null:manager.getPrimaryClip();
            if (data!=null && data.getItemCount()>0) clip[0]=String.valueOf(data.getItemAt(0).getText());
        });
        require(clip[0]!=null && clip[0].contains("你好") && clip[0].contains("语音") && clip[0].contains("文字"),"clipboard="+clip[0]);
        PadNotice notice=(PadNotice)field(service,"notice");
        require(notice!=null,"no notice");
        TextView line=(TextView)field(notice,"line");
        require((boolean)field(notice,"shown") && "内容已录入剪贴板".contentEquals(line.getText()),"notice not shown");
        require(line.isAttachedToWindow() && line.getAlpha()>0.5f,"notice not visible");
        SystemClock.sleep(1450);
        require(!(boolean)field(notice,"shown"),"notice did not fade");
        report.append(" CLIPBOARD_COPY_OK NOTICE_FADE_OK");
    }
    @Override public void onStart(){
        Bundle out=new Bundle();int code=Activity.RESULT_CANCELED;
        android.util.Log.i("YuliuSmoke","onStart");
        try{
            boolean liveAudio="acoustic".equals(probe) || "soundbox".equals(probe);
            boolean clipboardProbe="clipboard".equals(probe);
            if (!liveAudio && !clipboardProbe && !probe.isEmpty()) { ModelProbe.run(this,probe,report); code=Activity.RESULT_OK; return; }
            ModelLibrary choices=new ModelLibrary(getTargetContext());
            require(ModelLibrary.DEFAULT.equals(choices.selected(ModelLibrary.ASR)) && ModelLibrary.DEFAULT.equals(choices.selected(ModelLibrary.FIX)),"requires default offline models");
            android.util.Log.i("YuliuSmoke","models default ok");
            target=getTargetContext();
            android.util.Log.i("YuliuSmoke","starting activity");
            page=startActivitySync(new Intent(target,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            android.util.Log.i("YuliuSmoke","activity started");
            until("activity not focused",6500,()->page.hasWindowFocus());
            android.util.Log.i("YuliuSmoke","activity focused");
            until("automatic model preparation",120000,()->ModelFiles.running==null);
            long t=SystemClock.elapsedRealtime();
            runOnMainSync(()->target.startForegroundService(new Intent(target, DictationService.class)));
            until("engine load",45000,()->DictationService.active!=null && (boolean)field(DictationService.active,"loaded"));
            service=DictationService.active;
            report.append(" LOAD_MS=").append(SystemClock.elapsedRealtime()-t);
            if (liveAudio) { acoustic("acoustic".equals(probe)); report.append(" PASS");code=Activity.RESULT_OK;return; }
            if (clipboardProbe) { verifyClipboardFallback(); report.append(" PASS");code=Activity.RESULT_OK;return; }
            boolean clipboardOnly=service.clipboardMode();
            if (clipboardOnly) { verifyClipboardFallback(); }
            runOnMainSync(()->require(page.moveTaskToBack(true),"no background"));
            until("background",4000,()->!page.hasWindowFocus());
            runOnMainSync(()->{
                BroadcastReceiver receiver=(BroadcastReceiver)field(service,"screen");
                FloatingPad pad=(FloatingPad)field(service,"pad");
                boolean connected=Build.VERSION.SDK_INT>=33 && DirectInput.connected;
                receiver.onReceive(service,new Intent(Intent.ACTION_SCREEN_OFF));
                service.click();
                require(service.locked() && !service.listening() && !pad.anchor().isShown(),"screen-off must pause");
                receiver.onReceive(service,new Intent(Intent.ACTION_SCREEN_ON));
                receiver.onReceive(service,new Intent(Intent.ACTION_USER_PRESENT));
                require(pad==field(service,"pad") && (!connected || DirectInput.connected),"standby reconnected");
                require(DictationService.active==service && !service.locked() && !service.listening()
                        && pad.anchor().isShown(),"unlock must restore standby only");
                report.append(" STANDBY_OK");
            });
            verifyMicTimingOnly();
            if (clipboardOnly) report.append(" DIRECT_SYNTHETIC_SKIPPED");
            else { synthetic(false,false);synthetic(true,false);synthetic(true,true); }
            runOnMainSync(()->{target.stopService(new Intent(target,DictationService.class));});
            until("shutdown",6000,()->DictationService.active==null);
            report.append(" STOPPED PASS");code=Activity.RESULT_OK;
        } catch(Throwable ex){report.append(" FAIL ").append(android.util.Log.getStackTraceString(ex));}
        finally{
            if(target!=null)target.stopService(new Intent(target,DictationService.class));
            if(allowCapture!=null)allowCapture.countDown();
            if(page!=null)runOnMainSync(()->page.finishAndRemoveTask());
            out.putString("stream",report.toString());finish(code,out);
        }
    }
}
