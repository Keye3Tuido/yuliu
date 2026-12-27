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
        // A short pause must not send a 2-4 character fragment to the model.
        assert s.preview("我们在座",0).equals("我们在座");
        s.preview("我们在座",350); drained(); assert seen.isEmpty();
        assert s.preview("我们在座",360).equals("我们在座");
        String live="我们在座讨论项目安排并且确认下一步要做的事情";
        s.preview(live,400); s.preview(live,750); drained();
        assert s.preview(live,800).equals("我们在做讨论项目安排并且确认下一步要做的事情");
        assert s.finish(live,()->false,p->{}).equals("我们在做讨论项目安排并且确认下一步要做的事情");
        assert seen.equals(List.of(live)) : seen;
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

    private static void finalRevisionReusesCompletedTranslations() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return "["+x+"]";},true);
        StringBuilder source=new StringBuilder("原句。");
        for (int i=0;i<20;i++) source.append("第").append(i).append("句。");
        String live=source.toString();
        s.preview(live,0);
        for (int i=0;i<=20;i++) { s.preview(live,350+i); drained(); }
        String translated=s.preview(live,400);
        assert seen.size()==21 && translated.endsWith("[第19句。]");
        seen.clear();
        String changed=live.replace("原句。","新句。").replace("第8句。","中间变化。")+"最后一字";
        String result=s.finish(changed,()->false,p->{});
        assert result.equals(translated.replace("原句。","新句。").replace("第8句。","中间变化。")+"[最后一字]") : result;
        assert seen.equals(List.of("新句。","中间变化。","最后一字")) : seen;
        StreamCorrection differentPrompt=new StreamCorrection(worker,x->"<"+x+">",true);
        assert differentPrompt.finish("新句。",()->false,p->{}).equals("<新句。>");
    }

    private static void boundedReuse() {
        List<String> seen=new ArrayList<>();
        StringBuilder text=new StringBuilder();
        for (int i=0;i<=256;i++) text.append("第").append(i).append("句。");
        text.append("第256句。第0句。");
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return x;},false);
        assert s.finish(text.toString(),()->false,p->{}).equals(text.toString());
        assert seen.size()==258 && seen.get(257).equals("第0句。");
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
        List<String> attempts=new ArrayList<>();
        StreamCorrection retry=new StreamCorrection(worker,x->{
            attempts.add(x); return attempts.size()==1 ? null : "已恢复";
        },false);
        assert retry.finish("失败。失败。",()->false,p->{}).equals("失败。已恢复");
        assert attempts.size()==2 && retry.fallback;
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

    private static void boundedTail() {
        CountDownLatch never=new CountDownLatch(1);
        StreamCorrection s=new StreamCorrection(worker,x->{ never.await(); return x; },false);
        String text="这是完整原文。尾字保留。";
        assert s.finish(text,()->false,p->{throw new AssertionError();},80).equals(text);
        assert s.fallback && !s.busy();
    }

    private static void punctuationRevisionKeepsPrefix() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return x.replace("在座","在做");},false);
        String live="我们今天在座讨论项目安排并且确认下一步要做的事情和负责的同事";
        s.preview(live,0); s.preview(live,350); drained();
        String before=s.preview(live,400);
        assert before.contains("在做") && seen.size()==1 : seen;
        seen.clear();
        String finalText="我们今天在座，讨论项目安排。并且确认下一步要做的事情和负责的同事。下一句";
        String result=s.finish(finalText,()->false,p->{});
        assert seen.equals(List.of("下一句")) : seen;
        assert result.equals(before+"。下一句") : result;
    }

    private static void changedWordsStillProcessOnlyChangedSuffix() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{seen.add(x);return x;},false);
        StringBuilder b=new StringBuilder();
        for(int i=0;i<20;i++) b.append("第").append(i).append("段。");
        String a=b.toString();
        s.preview(a,0); s.preview(a,350); drained();
        for(int i=0;i<30;i++){s.preview(a,360+i);drained();}
        String prefix=s.preview(a,400);
        assert prefix.equals(a) && seen.size()==20 : seen;
        seen.clear();
        String changed=a.replace("第10段。","第十段内容。");
        assert s.finish(changed,()->false,p->{}).equals(changed);
        // Unchanged later sentences hit the per-session completed cache.
        assert seen.equals(List.of("第十段内容。")) : seen;

    }


    private static void punctuationSeamsKeepOneStop() throws Exception {
        List<String> seen=new ArrayList<>();
        StreamCorrection s=new StreamCorrection(worker,x->{
            seen.add(x); return x.equals("第一段测试文本。") ? "你好。" : "，第二段测试文本。";
        },false);
        s.preview("第一段测试文本。",0); s.preview("第一段测试文本。",350); drained();
        String live="第一段测试文本。第二段测试文本。";
        assert s.preview(live,360).equals("你好。第二段测试文本。");
        seen.clear();
        String result=s.finish(live,()->false,p->{});
        assert result.equals("你好。第二段测试文本。") : result;
        assert seen.equals(List.of("第二段测试文本。")) : seen;
    }

    public static void main(String[] args) throws Exception {
        try {
            pauseAndCorrection(); asyncAndOrdered(); invalidation(); longInput();
            punctuationRevisionKeepsPrefix(); changedWordsStillProcessOnlyChangedSuffix();
            punctuationSeamsKeepOneStop();
            finalRevisionReusesCompletedTranslations(); boundedReuse();
            boundedTail();
            failureAndCancellation(); sensePreview(); latePunctuation(); wholeHours();
            System.out.println("PASS: streaming correction + translation, pause, ordering, bounded segments, stale edits and cancellation");
        } finally { worker.shutdownNow(); }
    }
}
