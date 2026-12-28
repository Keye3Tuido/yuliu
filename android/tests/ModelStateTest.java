package io.yuliu.mobile;

/** No Android runtime: guard the distinction between permissions, files and live readiness. */
public final class ModelStateTest {
    public static void main(String[] args) {
        assert HomeState.READY.pad(false,false)==HomeState.Pad.DISABLED;
        assert HomeState.READY.pad(true,false)==HomeState.Pad.READY;
        assert HomeState.CLIPBOARD_READY.pad(true,false)==HomeState.Pad.READY;
        assert HomeState.CLIPBOARD_READY.pad(false,false)==HomeState.Pad.DISABLED;
        assert HomeState.CLIPBOARD_LISTENING.pad(true,true)==HomeState.Pad.RECORDING;
        assert HomeState.CLIPBOARD_FINISHING.pad(false,false)==HomeState.Pad.FINISHING;
        assert HomeState.LOADING.pad(false,false)==HomeState.Pad.DISABLED;
        assert HomeState.LISTENING.pad(true,false)==HomeState.Pad.STARTING;
        assert HomeState.LISTENING.pad(true,true)==HomeState.Pad.RECORDING;
        assert HomeState.FINISHING.pad(true,false)==HomeState.Pad.FINISHING;
        assert HomeState.FINISHING.pad(false,false)==HomeState.Pad.FINISHING;
        for (HomeState stage : new HomeState[]{null,HomeState.LOADING,HomeState.LISTENING,HomeState.FINISHING,HomeState.READY}) {
            HomeState.Input connected=HomeState.Input.CONNECTED;
            HomeState state=HomeState.resolve(false,false,connected,true,true,true,false,stage,false);
            assert (state==HomeState.READY)==(stage==HomeState.READY);
            HomeState expected;
            if (stage==null) expected=HomeState.CLIPBOARD;
            else if (stage==HomeState.LOADING) expected=HomeState.LOADING;
            else if (stage==HomeState.LISTENING) expected=HomeState.CLIPBOARD_LISTENING;
            else if (stage==HomeState.FINISHING) expected=HomeState.CLIPBOARD_FINISHING;
            else expected=HomeState.CLIPBOARD_READY;
            assert HomeState.resolve(false,false,HomeState.Input.DISABLED,true,true,true,false,stage,true)==expected;
            assert HomeState.resolve(false,false,HomeState.Input.WAITING,true,true,true,false,stage,true)==expected;
            assert HomeState.resolve(false,false,HomeState.Input.UNKNOWN,true,true,true,false,stage,true)==expected;
            assert HomeState.resolve(true,false,connected,true,true,true,false,stage,false)==HomeState.TRANSFER;
            assert HomeState.resolve(false,false,HomeState.Input.DISABLED,true,true,true,false,stage,false)==HomeState.INPUT;
            assert HomeState.resolve(false,false,connected,false,true,true,false,stage,false)==HomeState.OVERLAY;
            assert HomeState.resolve(false,false,HomeState.Input.DISABLED,false,true,true,false,stage,true)==HomeState.OVERLAY;
            assert HomeState.resolve(false,false,connected,true,false,true,false,stage,false)==HomeState.AUDIO;
            assert HomeState.resolve(false,false,HomeState.Input.DISABLED,true,false,true,false,stage,true)==HomeState.AUDIO;
            assert HomeState.resolve(false,false,HomeState.Input.WAITING,true,true,true,false,stage,false)==HomeState.BINDING;
            assert HomeState.resolve(false,false,HomeState.Input.UNKNOWN,true,true,true,false,stage,false)==HomeState.CHECK_INPUT;
            assert HomeState.resolve(false,false,HomeState.Input.LEGACY,true,true,true,false,stage,false)==HomeState.KEYBOARD;
        }
        HomeState.Input connected=HomeState.Input.CONNECTED;
        assert HomeState.resolve(false,false,connected,true,true,true,false,null,false)==HomeState.IDLE;
        assert HomeState.resolve(false,false,HomeState.Input.DISABLED,true,true,true,false,null,true)==HomeState.CLIPBOARD;
        assert HomeState.resolve(false,false,connected,true,true,false,false,null,false)==HomeState.MISSING;
        assert HomeState.resolve(false,false,connected,true,true,true,true,null,false)==HomeState.FAILED;
        assert HomeState.resolve(false,true,connected,true,true,true,false,null,false)==HomeState.STARTING;
        assert HomeState.resolve(false,false,connected,true,true,true,false,HomeState.READY,false)==HomeState.READY;
        assert HomeState.resolve(false,false,HomeState.Input.DISABLED,true,true,true,false,HomeState.READY,true)==HomeState.CLIPBOARD_READY;
        for (HomeState state:HomeState.values()) if (state!=HomeState.READY) assert !state.title.contains("可以听写");
        assert HomeState.INPUT.help.contains("后台运行") && HomeState.INPUT.help.contains("重新开启");
        assert HomeState.CLIPBOARD.title.contains("无障碍未开启");
        assert HomeState.CLIPBOARD.help.contains("剪贴板") && HomeState.CLIPBOARD.help.contains("粘贴");
        assert HomeState.CLIPBOARD_READY.help.contains("剪贴板");

        TransferProgress p=new TransferProgress();
        p.update(0,10000000,"正在连接",100);
        assert p.percent()==-1 && p.detail(5500).contains("等待响应");
        p.update(0,10000000,"正在下载",6000);
        p.update(2500000,10000000,"正在下载",7000);
        assert p.percent()==25 && p.detail(7000).contains("2.5 MB/s");
        p.update(0,10000000,"正在重试",7100);
        assert p.percent()==-1 && !p.detail(7100).contains("MB/s");
        p.update(700000,0,"正在导入",7500);
        assert p.percent()==-1 && p.detail(7500).contains("0.7 MB");
        p.update(2_000_000_000L,2_400_000_000L,"正在解压",7600);
        assert p.percent()==83 && !p.detail(14000).contains("等待响应");
        p.update(100,100,"试运行模型",15000);
        assert p.percent()==-1 && p.detail(15000).contains("验证通过");
        p.update(0,0,"正在取消",16000);
        assert p.percent()==-1 && p.phase().equals("正在取消");
        System.out.println("PASS: home readiness, clipboard fallback, permission blocking, progress, speed, unpack, retry, stall and cancel");
    }
}