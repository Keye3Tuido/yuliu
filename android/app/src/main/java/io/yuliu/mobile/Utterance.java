package io.yuliu.mobile;

import android.media.*;
import android.os.Process;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Capture and decoding use different threads. A slow decode never silently drops speech. */
final class Utterance {
    interface Listener {
        void ready();
        void level(float value);
        void preview(String text);
        void finished(String text, String error);
    }

    static final int RATE = 16000, FRAME = 320;
    private final ArrayBlockingQueue<short[]> pending = new ArrayBlockingQueue<>(150);
    private final Listener listener;
    private volatile boolean stop, discard, closed;
    private volatile String failure = "";

    Utterance(Listener listener) { this.listener = listener; }

    void end(boolean cancel) {
        if (cancel) discard = true;
        stop = true;
    }

    void capture() {
        AudioRecord recorder = null;
        try {
            Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
            if (stop) return;
            int min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            if (min <= 0) throw new IllegalStateException();
            recorder = new AudioRecord(MediaRecorder.AudioSource.MIC, RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min * 2, 6400));
            if (stop) return;
            recorder.startRecording();
            if (recorder.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) throw new IllegalStateException();
            boolean first = true;
            int untilLevel=0;
            while (!stop) {
                short[] frame = new short[FRAME];
                int got = recorder.read(frame, 0, FRAME, AudioRecord.READ_BLOCKING);
                if (got <= 0) throw new IllegalStateException();
                AudioRecordingConfiguration cfg = recorder.getActiveRecordingConfiguration();
                if (cfg != null && cfg.isClientSilenced()) {
                    failure = "麦克风不可用，请检查系统开关或通话状态";
                    break;
                }
                if (!pending.offer(got == FRAME ? frame : Arrays.copyOf(frame, got))) {
                    failure = "处理速度不足，请缩短本段重试";
                    break;
                }
                if (first) { first = false; listener.ready(); }
                if ((untilLevel-=got)<=0) {
                    untilLevel=RATE/16;
                    double sum=0;
                    for (int i=0;i<got;i++) sum+=(double)frame[i]*frame[i];
                    listener.level((float)Math.min(1,Math.sqrt(sum/got)/5200));
                }
            }
        } catch (RuntimeException e) {
            failure = "启动录音失败，请检查麦克风权限或占用";
        } finally {
            if (recorder != null) {
                try { recorder.release(); } catch (RuntimeException ignored) {}
            }
            closed = true;
        }
    }

    void decode(Engines engine) {
        String text = "", displayed = "";
        try {
            while (!closed || !pending.isEmpty()) {
                short[] block = pending.poll(40, TimeUnit.MILLISECONDS);
                if (discard || !failure.isEmpty()) continue;
                String next = block==null ? "" : engine.accept(block, block.length, false);
                if (next.isEmpty()) next=engine.sensePreview();
                if (!next.isEmpty()) text=next;
                if (discard || text.isEmpty()) continue;
                // Tick even when the ASR hypothesis does not change: collect the worker
                // result during pauses, not just when the next word arrives.
                String display=engine.preview(text,System.nanoTime()/1_000_000L);
                if (!display.isEmpty() && !display.equals(displayed) && !discard) {
                    displayed=display; listener.preview(display);
                }
            }
            if (!discard && failure.isEmpty()) {
                String finalText = engine.accept(new short[0], 0, true);
                if (!finalText.isEmpty()) text = finalText;
                if (!discard && !text.isEmpty()) text = engine.finish(text,()->discard,
                        value->{ if (!discard) listener.preview(value); });
            }
        } catch (Exception | LinkageError error) {
            failure = "本段识别失败，请重新开启听写";
            stop = true;
        } finally {
            pending.clear();
            try { engine.reset(); }
            catch (RuntimeException | LinkageError broken) { failure="识别会话重置失败，请重新开启听写"; }
            listener.finished(discard ? "" : text, discard ? "" : failure);
        }
    }
}
