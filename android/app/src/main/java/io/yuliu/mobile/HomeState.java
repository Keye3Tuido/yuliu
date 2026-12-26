package io.yuliu.mobile;

/** A selected model is not a running recognizer. Only READY permits the ready message. */
enum HomeState {
    TRANSFER("模型尚未准备好", "请等待底部任务完成，或取消任务后重试。", "模型准备中…"),
    MISSING("缺少语音识别模型", "请在「模型与修正」中切换内置识别模型后重试。", "前往模型与修正"),
    INPUT("需要无障碍权限", "请开启「语流 · 直接输入」，可继续使用当前键盘。", "打开无障碍设置"),
    BINDING("直接输入已开启", "正在等待系统连接服务，无需重复授权。若长时间未连接，可查看后台运行设置。", "查看连接说明"),
    CHECK_INPUT("直接输入尚未连接", "无法读取系统开关状态，请在设置中核对连接。", "查看连接说明"),
    KEYBOARD("设置语音输入法", "请先启用「语流 · 语音输入法」，再切换到它。", "设置语音输入法"),
    OVERLAY("需要悬浮窗权限", "允许语流在其他应用上显示听写图标。", "允许悬浮窗"),
    AUDIO("需要麦克风权限", "请允许语流在听写时使用麦克风。", "允许麦克风"),
    BACKGROUND("需要允许后台启动", "在系统「应用启动管理」找到语流，关闭自动管理，选手动管理，允许后台启动或后台活动。没有该选项时，检查应用电池设置，允许后台运行。返回语流后确认。", "设置后台启动"),
    STARTING("正在启动悬浮听写", "正在准备识别模型，请稍候。", "正在启动…"),
    LOADING("模型准备中", "加载完成后才能使用悬浮图标。", "停止准备"),
    FAILED("识别模型未能加载", "请检查存储空间，或在「模型与修正」切换识别模型后重试。", "重试加载模型"),
    IDLE("悬浮听写未开启", "开启后将加载识别模型。首次使用会自动解压内置文件。", "开启悬浮听写"),
    READY("已就绪，可以听写", "点选输入框，再轻点或按住悬浮图标。", "关闭待命"),
    LISTENING("正在听写", "按识别进度写入，翻译按片段显示。", "关闭待命"),
    FINISHING("正在收尾", "本段处理完成后可再次听写。", "关闭待命");

    final String title, help, action;
    HomeState(String title,String help,String action) { this.title=title; this.help=help; this.action=action; }

    enum Input { CONNECTED, DISABLED, WAITING, UNKNOWN, LEGACY }

    enum Pad { DISABLED, READY, STARTING, RECORDING, FINISHING }
    Pad pad(boolean editor, boolean micReady) {
        if (this==FINISHING) return Pad.FINISHING;
        if (this==LISTENING) return micReady ? Pad.RECORDING : Pad.STARTING;
        if (!editor) return Pad.DISABLED;
        return this==READY ? Pad.READY : Pad.STARTING;
    }

    static HomeState resolve(boolean transfer,boolean starting,Input input,boolean overlay,boolean mic,boolean background,
                             boolean available,boolean failed,HomeState service) {
        if (transfer) return TRANSFER;
        if (starting) return STARTING;
        if (!available && service==null) return MISSING;
        if (input==Input.LEGACY) return KEYBOARD;
        if (input==Input.WAITING) return BINDING;
        if (input==Input.UNKNOWN) return CHECK_INPUT;
        if (input!=Input.CONNECTED) return INPUT;
        if (!overlay) return OVERLAY;
        if (!mic) return AUDIO;
        if (service!=null) return service;
        if (!background) return BACKGROUND;
        return failed ? FAILED : IDLE;
    }
}
