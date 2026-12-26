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
    public void onCreate(Bundle extras) { super.onCreate(extras); probe=extras==null?"":extras.getString("models",""); start(); }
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
    private void touch(int action,long ms) {
        runOnMainSync(()->{
            ImageView v=(ImageView)field(field(service,"pad"),"key");
            require(v.isShown() && v.isAttachedToWindow(),"no overlay");
            long now=SystemClock.uptimeMillis();
            MotionEvent event=MotionEvent.obtain(now,ms,action,20f,20f,0);
            try {require(v.dispatchTouchEvent(event),"not handled");}finally{event.recycle();}
        });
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
            EditorSession.start(text -> c.commitText(text, 1), Editors::lost);
        });
        long t=SystemClock.uptimeMillis();
        touch(MotionEvent.ACTION_DOWN,t);
        if(!hold)touch(MotionEvent.ACTION_UP,t+40);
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
        runOnMainSync(()->require(destination[0].getText().toString().equals("甲乙"),"partial result written"));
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
    @Override public void onStart(){
        Bundle out=new Bundle();int code=Activity.RESULT_CANCELED;
        try{
            if (!probe.isEmpty()) { ModelProbe.run(this,probe,report); code=Activity.RESULT_OK; return; }
            target=getTargetContext();
            page=startActivitySync(new Intent(target,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            until("activity not focused",6500,()->page.hasWindowFocus());
            long t=SystemClock.elapsedRealtime();
            runOnMainSync(()->target.startForegroundService(new Intent(target, DictationService.class)));
            until("engine load",45000,()->DictationService.active!=null && (boolean)field(DictationService.active,"loaded"));
            service=DictationService.active;
            report.append(" LOAD_MS=").append(SystemClock.elapsedRealtime()-t);
            runOnMainSync(()->require(page.moveTaskToBack(true),"no background"));
            until("background",4000,()->!page.hasWindowFocus());
            verifyMicTimingOnly();
            synthetic(false,false);synthetic(true,false);synthetic(true,true);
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
