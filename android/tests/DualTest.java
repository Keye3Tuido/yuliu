package io.yuliu.mobile;

import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

public final class DualTest {
    public static void main(String[] args) throws Exception {
        assert CandidateChoice.choose("", "五语",null).equals("五语");
        assert CandidateChoice.choose("hello", "",null).equals("hello");
        assert CandidateChoice.choose("听见他早上", "听日下昼三点我哋喺会议室开会。",null).startsWith("听日");
        assert CandidateChoice.choose("Asuno kai", "明日の会議",null).equals("明日の会議");
        assert CandidateChoice.choose("test", "회의 시작",null).equals("회의 시작");
        assert CandidateChoice.choose("不要取消", "明日の会議",null).equals("不要取消");
        assert CandidateChoice.choose("下午三点", "明日4時です",null).equals("下午三点");
        for (String[] pair:new String[][]{{"小王","小黄"},{"下午3点","下午4点"},{"不要取消","要取消"},{"1.5","15"},{"-3","3"}}) {
            assert CandidateChoice.choose(pair[0],pair[1],(a,b)->{throw new AssertionError();}).equals(pair[0]);
        }
        assert CandidateChoice.choose("你好", "你好。",(a,b)->"B").equals("你好");
        assert CandidateChoice.choose("你好", "你好。",(a,b)->a.endsWith("。")?"A":"B").equals("你好。");
        assert CandidateChoice.choose("你好", "你好。",(a,b)->{throw new IllegalStateException();}).equals("你好");
        short[] frame=new short[320]; Arrays.fill(frame,(short)980);
        CountDownLatch started=new CountDownLatch(1), closed=new CountDownLatch(1);
        Thread caller=Thread.currentThread();
        int[] total={0};
        try (SenseSegments segments=new SenseSegments((pcm,count)->{
            assert Thread.currentThread()!=caller && count>0 && count<=320000;
            total[0]+=count; started.countDown(); return "片段";
        },closed::countDown)) {
            for(int n=0;n<400;n++) segments.append(frame,320,false);
            segments.append(new short[4000],4000,false);
            assert started.await(2,TimeUnit.SECONDS); // Speech is still being captured.
            segments.append(frame,320,false); segments.reset();
            segments.append(new short[1600],1600,true);
            assert segments.finish().isEmpty();
            for (int i=0;i<1100;i++) segments.append(frame,320,false);
            segments.append(frame,0,true);
            assert segments.finish().equals("片段片段") && total[0]==132000+352000;
        }
        assert closed.await(2,TimeUnit.SECONDS);
        System.out.println("PASS: five-language routing, conflict protection, parallel segmentation, reset, release");
    }
}
