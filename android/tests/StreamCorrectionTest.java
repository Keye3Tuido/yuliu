package io.yuliu.mobile;

import java.util.*;
import java.util.concurrent.*;

/** Real worker, deterministic ASR clock, no Android runtime or microphone. */
public final class StreamCorrectionTest {
    private static final ExecutorService worker=Executors.newSingleThreadExecutor();

    private static void drained() throws Exception {
        worker.submit(()->{}).get(2,TimeUnit.SECONDS);
    }

    private static void pauseAndCorrection() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return x.replace("在座","在做");},false);
        assert s.preview("我们在座",0).equals("我们在座");
        s.preview("我们在座",349); drained(); assert seen.isEmpty();
        s.preview("我们在座",350); drained();
        assert s.preview("我们在座测试",360).equals("我们在做测试");
        assert s.finish("我们在座测试",()->false,p->{}).equals("我们在做测试");
        assert seen.equals(List.of("我们在座","测试")) : seen;
    }

    private static void latePunctuation() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return "Hello.";},true);
        s.preview("你好",0); s.preview("你好",350); drained();
        assert s.finish("你好。",()->false,p->{}).equals("Hello.");
        assert seen.equals(List.of("你好"));
    }

    private static void asyncAndOrdered() throws Exception {
        CountDownLatch started=new CountDownLatch(1), release=new CountDownLatch(1);
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{
            seen.add(x); started.countDown();
            if (!release.await(2,TimeUnit.SECONDS)) throw new TimeoutException();
            return x.equals("首句。") ? "First." : "Second.";
        },true);
        assert s.preview("首句。",0).isEmpty();
        assert s.preview("首句。次句",180).isEmpty();
        assert started.await(2,TimeUnit.SECONDS);
        assert s.preview("首句。次句。",540).isEmpty() && s.busy();
        release.countDown(); drained();
        assert s.preview("首句。次句。",850).equals("First.");
        assert s.finish("首句。次句。",()->false,p->{}).equals("First. Second.");
        assert seen.equals(List.of("首句。","次句。")) : seen;
    }

    private static void invalidation() throws Exception {
        StreamCorrection s=new StreamCorrection(worker,x->"["+x+"]",true);
        s.preview("甲。乙。",0); s.preview("甲。乙。",180); drained();
        s.preview("甲。乙。",200); drained();
        assert s.preview("甲。乙。",220).equals("[甲。][乙。]");
        assert s.preview("甲。丙。",240).equals("[甲。]");
        assert s.finish("甲。丙。",()->false,p->{}).equals("[甲。][丙。]");
        CountDownLatch start=new CountDownLatch(1);
        s=new StreamCorrection(worker,x->{
            if (x.equals("不要。")) {start.countDown(); new CountDownLatch(1).await(2,TimeUnit.SECONDS);}
            return x;
        },true);
        s.preview("不要。",0); s.preview("不要。",180);
        assert start.await(2,TimeUnit.SECONDS);
        assert s.preview("新版。",200).isEmpty();
        assert s.finish("新版。",()->false,p->{}).equals("新版。");
    }

    private static void longInput() {
        String source=("测".repeat(63)+"😀甲 12.34 on Friday 中文 ").repeat(12);
        List<String> seen=new ArrayList<>(), snapshots=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return x;},false);
        assert s.finish(source,()->false,snapshots::add).equals(source);
        assert !s.fallback && seen.size()>10 && !snapshots.isEmpty();
        for (String chunk:seen) {
            assert chunk.length()<=64 && !Character.isHighSurrogate(chunk.charAt(chunk.length()-1));
            assert !Character.isLowSurrogate(chunk.charAt(0));
            if (chunk.contains("12")) assert chunk.contains("12.34") : chunk;
        }
    }

    private static void failureAndCancellation() throws Exception {
        StreamCorrection s=new StreamCorrection(worker,x->{
            if (x.equals("失败。")) throw new TimeoutException();
            if (x.equals("无效。")) return "";
            return "OK";
        },true);
        assert s.finish("开头。失败。无效。尾句。",()->false,p->{}).equals("OK失败。无效。OK");
        assert s.fallback;
        CountDownLatch started=new CountDownLatch(1);
        s=new StreamCorrection(worker,x->{
            started.countDown(); new CountDownLatch(1).await(2,TimeUnit.SECONDS); return "late";
        },true);
        assert s.finish("取消。尾句。",()->started.getCount()==0,p->{throw new AssertionError();}).isEmpty();
        drained();
    }

    private static void wholeHours() {
        String source=Proofread.translationSource("明天上午3点开会，12点结束。");
        assert source.equals("明天上午3:00开会，12:00结束。");
        String ok="Meet tomorrow at 3:00 and finish at 12:00.";
        assert Proofread.chooseTranslation(source,ok).equals(ok);
        assert Proofread.chooseTranslation(source,ok.replace("3:00","3:05")).equals(source);
        for (String raw:List.of("3点心","3点30","3点半","3点5","3点多","3点一刻","24点","123点","1.3点","3点钟方向"))
            assert Proofread.translationSource(raw).equals(raw) : raw;
    }

    private static void sensePreview() throws Exception {
        CountDownLatch second=new CountDownLatch(1), release=new CountDownLatch(1);
        try (SenseSegments s=new SenseSegments((samples,count)->{
            if (samples[0]==1000) return "首段";
            second.countDown(); release.await(2,TimeUnit.SECONDS); return "末段";
        },()->{})) {
            short[] chunk=new short[320]; Arrays.fill(chunk,(short)1000);
            for (int i=0;i<1000;i++) s.append(chunk,chunk.length,false);
            Arrays.fill(chunk,(short)2000);
            for (int i=0;i<10;i++) s.append(chunk,chunk.length,i==9);
            assert second.await(2,TimeUnit.SECONDS);
            assert s.preview().equals("首段"); release.countDown();
            assert s.finish().equals("首段末段");
            assert s.preview().isEmpty();
        }
    }

    public static void main(String[] args) throws Exception {
        try {
            pauseAndCorrection(); asyncAndOrdered(); invalidation(); longInput();
            failureAndCancellation(); sensePreview(); latePunctuation(); wholeHours();
            System.out.println("PASS: streaming correction + translation, pause, ordering, bounded segments, stale edits and cancellation");
        } finally { worker.shutdownNow(); }
    }
}
