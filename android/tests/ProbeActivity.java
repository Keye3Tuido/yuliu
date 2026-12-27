package io.yuliu.mobile;

import android.app.Activity;
import android.content.*;
import android.media.*;
import android.os.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;

/** Standalone device probe: one EditText, real app DirectInput, text changes logged to a file. */
public final class ProbeActivity extends Activity {
    private EditText box;
    private File logFile;
    private AudioTrack track;
    private final BroadcastReceiver control = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            if ("io.yuliu.mobile.test.PLAY".equals(i.getAction())) play();
        }
    };
    private void record(String kind, String text) {
        int s=box==null?0:box.getSelectionStart(), e=box==null?0:box.getSelectionEnd();
        String line=SystemClock.elapsedRealtime()+" "+kind+" sel="+s+","+e+" len="+text.length()+" text="+text.replace("\n","\\n")+"\n";
        try (FileOutputStream out=new FileOutputStream(logFile,true)) { out.write(line.getBytes(StandardCharsets.UTF_8)); }
        catch (IOException ignored) {}
    }
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        box=new EditText(this);
        box.setId(View.generateViewId());
        box.setSaveEnabled(false);
        box.setShowSoftInputOnFocus(false);
        box.setTextSize(24);
        setContentView(box);
        logFile=new File(getExternalFilesDir(null),"probe.log");
        try { if (logFile.exists()) logFile.delete(); } catch (RuntimeException ignored) {}
        box.setText("甲乙");
        box.setSelection(1);
        record("INIT",box.getText().toString());
        box.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s,int start,int count,int after) { record("BEFORE",s.toString()); }
            public void onTextChanged(CharSequence s,int start,int before,int count) { record("CHANGE",s.toString()); }
            public void afterTextChanged(Editable s) {}
        });
        box.requestFocus();
        registerReceiver(control,new IntentFilter("io.yuliu.mobile.test.PLAY"),Context.RECEIVER_EXPORTED);
    }
    @Override protected void onResume() { super.onResume(); box.requestFocus(); }
    @Override protected void onDestroy() {
        try { unregisterReceiver(control); } catch (RuntimeException ignored) {}
        if (track!=null) track.release();
        super.onDestroy();
    }
    private void play() {
        try (InputStream in=getAssets().open("fixture.pcm")) {
            byte[] sound=in.readAllBytes();
            byte[] padded=new byte[sound.length+22400];
            System.arraycopy(sound,0,padded,22400,sound.length);
            record("PLAY",box.getText().toString());
            track=new AudioTrack.Builder()
                    .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                    .setAudioFormat(new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                    .setBufferSizeInBytes(padded.length).setTransferMode(AudioTrack.MODE_STATIC).build();
            track.write(padded,0,padded.length);
            track.play();
            record("PLAYING",box.getText().toString());
        } catch (Exception error) { record("ERROR",String.valueOf(error)); }
    }
}
