package io.yuliu.mobile;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.*;

/** One offline decoder per standby. Queue complete PCM slices, never the live capture buffer. */
final class SenseSegments implements AutoCloseable {
    interface Decoder { String decode(short[] audio, int count) throws Exception; }
    private static final int RATE=16000, MAX=20*RATE;
    private final short[] buffer=new short[MAX];
    private final Decoder decoder;
    private final Runnable release;
    private final ExecutorService worker=Executors.newSingleThreadExecutor(r->new Thread(r,"sensevoice"));
    private final ArrayList<Future<String>> pending=new ArrayList<>();
    private int size, quiet;
    private final StringBuilder result=new StringBuilder();
    private String snapshot="";

    SenseSegments(Decoder decoder,Runnable release) { this.decoder=decoder; this.release=release; }

    void append(short[] pcm,int count,boolean last) {
        for (int i=0;i<count;i++) {
            short sample=pcm[i];
            buffer[size++]=sample;
            quiet=Math.abs((int)sample)<320 ? quiet+1 : 0;
            if (size==MAX || (size>=RATE*8 && quiet>=RATE/4)) submit();
        }
        if (last && size>0) submit();
    }

    private void submit() {
        if (quiet<size && size>=RATE/10) {
            short[] slice=Arrays.copyOf(buffer,size);
            pending.add(worker.submit(()->{
                try { return decoder.decode(slice,slice.length); }
                finally { Arrays.fill(slice,(short)0); }
            }));
        }
        Arrays.fill(buffer,0,size,(short)0);
        size=quiet=0;
    }

    private void collect(long deadline,boolean wait) throws Exception {
        while (!pending.isEmpty()) {
            Future<String> job=pending.get(0);
            if (!wait && !job.isDone()) return;
            String text=job.get(Math.max(0,deadline-System.nanoTime()),TimeUnit.NANOSECONDS).trim();
            pending.remove(0);
            if (text.isEmpty()) continue;
            if (result.length()>0 && text.charAt(0)<128) result.append((char)32);
            result.append(text);
            if (result.length()>8192) throw new IllegalStateException("识别结果过长");
            snapshot=result.toString();
        }
    }

    String preview() throws Exception {
        collect(0,false);
        return snapshot;
    }

    String finish() throws Exception {
        try {
            collect(System.nanoTime()+TimeUnit.SECONDS.toNanos(15),true);
            return snapshot;
        } finally { reset(); }
    }

    void reset() {
        result.setLength(0); snapshot="";
        for (Future<String> job:pending) job.cancel(false);
        pending.clear();
        Arrays.fill(buffer,0,size,(short)0);
        size=quiet=0;
    }

    public void close() {
        reset();
        // A canceled native decode may still be running. Release on its own worker, never concurrently.
        worker.execute(release);
        worker.shutdown();
    }
}
