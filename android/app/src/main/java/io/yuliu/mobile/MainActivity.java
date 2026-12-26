package io.yuliu.mobile;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;

public final class MainActivity extends Activity {
    private TextView state, start, permission, mic, notification, result, copy, forget, detail;
    private int dp(int n) {return Ui.dp(this,n);}
    private static boolean live(){return DictationService.active!=null;}
    private boolean allowed(String p){return checkSelfPermission(p)==PackageManager.PERMISSION_GRANTED;}

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        LinearLayout page = column(); int pad=dp(20);
        page.setPadding(pad,dp(20),pad,dp(28));
        scroll.addView(page,new ScrollView.LayoutParams(-1,-2));
        setContentView(scroll);
        if (Build.VERSION.SDK_INT >= 35) scroll.setOnApplyWindowInsetsListener((v,i)->{
            Insets o = i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
            v.setPadding(o.left, o.top, o.right, o.bottom);return i;
        });
        LinearLayout content = column();
        LinearLayout.LayoutParams bounds = new LinearLayout.LayoutParams(Math.min(dp(550),
                getResources().getDisplayMetrics().widthPixels-2*pad),-2);
        bounds.gravity=Gravity.CENTER_HORIZONTAL;page.addView(content,bounds);
        LinearLayout brand=new LinearLayout(this);brand.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo=new ImageView(this);logo.setImageResource(getApplicationInfo().icon);
        brand.addView(logo,dp(40),dp(40));
        brand.addView(Ui.label(this,"  语流",24,Ui.INK,true),new LinearLayout.LayoutParams(0,-2,1));
        brand.addView(Ui.label(this,"本地识别  ·  0.1",13,Ui.MUTED,true));
        row(content,brand,0);
        LinearLayout top = card(content,22,Ui.INK);
        state=Ui.label(this,"未开启",23,Color.WHITE,true); row(top,state,0);
        state.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        detail=Ui.label(this,"",14,0xffc8ded9,false); row(top,detail,10);
        start=Ui.button(this,"开启悬浮听写",Ui.MINT,Ui.GREEN,v->toggle());row(top,start,18);
        row(content,Ui.label(this,"使用权限",16,Ui.INK,true),24);
        LinearLayout rights=card(content,10,Color.WHITE);
        permission=entry(rights,"悬浮窗",v->openSettings(Settings.ACTION_MANAGE_OVERLAY_PERMISSION));
        mic=entry(rights,"麦克风",v->ask(Manifest.permission.RECORD_AUDIO,31));
        if (Build.VERSION.SDK_INT>=33) notification=entry(rights,"通知（可选）",v->ask(Manifest.permission.POST_NOTIFICATIONS,32));
        row(content,Ui.label(this,"本次听写",16,Ui.INK,true),22);
        LinearLayout output=card(content,10,Color.WHITE);
        result=Ui.label(this,"",17,Ui.INK,false);result.setTextIsSelectable(true);row(output,result,0);
        LinearLayout bar=new LinearLayout(this);
        copy=Ui.button(this,"复制文字",Ui.GREEN,Color.WHITE,v->Ui.copy(this,DictationService.last));
        forget=Ui.button(this,"清空",Ui.MINT,Ui.GREEN,v->DictationService.forget());
        bar.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
        LinearLayout.LayoutParams wipe=new LinearLayout.LayoutParams(-2,-2);wipe.leftMargin=dp(10);bar.addView(forget,wipe);
        row(output,bar,18);
        row(content,Ui.label(this,"使用方法",16,Ui.INK,true),24);
        row(content,Ui.label(this,"点一下听写，再点一下结束。按住超过 330 毫秒则松手结束。拖动左侧手柄调整位置，点左侧展开结果；复制后在目标应用粘贴。",14,Ui.MUTED,false),10);
        row(content,Ui.label(this,"待命显示系统通知，不持续录音。录音最多 2 分钟，熄屏会退出。仅在内存保留最近一段文字，复制会写入系统剪贴板。模型和音频均在设备端处理。",13,Ui.MUTED,false),12);
    }

    private LinearLayout column(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    private void row(LinearLayout parent,View v,int margin){
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(margin);parent.addView(v,p);
    }
    private LinearLayout card(LinearLayout parent,int margin,int color){
        LinearLayout c=column();int d=dp(18);c.setPadding(d,d,d,d);c.setBackground(Ui.fill(this,color,24));row(parent,c,margin);return c;
    }
    private TextView entry(LinearLayout parent,String label,View.OnClickListener handler){
        LinearLayout l=new LinearLayout(this);l.setGravity(Gravity.CENTER_VERTICAL);
        l.addView(Ui.label(this,label,16,Ui.INK,false),new LinearLayout.LayoutParams(0,-2,1));
        TextView action=Ui.button(this,"设置",Ui.MINT,Ui.GREEN,handler);l.addView(action);
        row(parent,l,parent.getChildCount()==0?0:8);return action;
    }
    private void openSettings(String action){
        try{startActivity(new Intent(action,Uri.fromParts("package",getPackageName(),null)));}
        catch(ActivityNotFoundException e){ Toast.makeText(this,"请在系统设置的应用权限中开启",Toast.LENGTH_LONG).show(); }
    }
    private void ask(String perm,int id){
        if (allowed(perm) || (getPreferences(0).getBoolean(perm,false)&&!shouldShowRequestPermissionRationale(perm)))
            openSettings(Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
        else {getPreferences(0).edit().putBoolean(perm,true).apply();requestPermissions(new String[]{perm},id);}
    }
    private void toggle(){
        if (live()) {stopService(new Intent(this,DictationService.class));return;}
        if (!Settings.canDrawOverlays(this)) {openSettings(Settings.ACTION_MANAGE_OVERLAY_PERMISSION);return;}
        if (!allowed(Manifest.permission.RECORD_AUDIO)) {ask(Manifest.permission.RECORD_AUDIO,31);return;}
        try {
            startForegroundService(new Intent(this,DictationService.class));
            start.setEnabled(false); start.setText("正在启动…");
        } catch (RuntimeException e) {Toast.makeText(this,"请在前台重试并检查系统权限",Toast.LENGTH_LONG).show();sync();}
    }
    private void sync(){
        boolean overlay=Settings.canDrawOverlays(this), audio=allowed(Manifest.permission.RECORD_AUDIO);
        if (live() && !(overlay&&audio)) stopService(new Intent(this,DictationService.class));
        permission.setText(overlay?"已允许":"去开启");mic.setText(audio?"已允许":"去允许");
        if (notification!=null) notification.setText(allowed(Manifest.permission.POST_NOTIFICATIONS)?"已允许":"去允许");
        String recent=DictationService.last, part=DictationService.preview;
        state.setText(DictationService.status);
        detail.setText(live()?"跨应用悬浮球已启用 · 关闭待命可释放模型和录音资源。":"首次运行需要约 200 MB 存储。打开后等悬浮按钮显示「听写」，按下变红再说话。");
        start.setEnabled(true);start.setText(live()?"关闭待命":!overlay?"允许悬浮窗":!audio?"允许麦克风":"开启悬浮听写");
        result.setText(!part.isEmpty()?part:recent.isEmpty()?"识别结束后，文字会显示在这里。":recent);
        result.setTextColor(part.isEmpty()&&recent.isEmpty()?Ui.MUTED:Ui.INK);
        for(TextView b:new TextView[]{copy,forget}){b.setEnabled(!recent.isEmpty()&&part.isEmpty());b.setAlpha(b.isEnabled()?1f:0.45f);}
    }
    @Override public void onRequestPermissionsResult(int code,String[] p,int[] results){
        super.onRequestPermissionsResult(code,p,results);sync();
    }
    @Override protected void onStart(){super.onStart();DictationService.refresh=this::sync;sync();}
    @Override protected void onResume(){super.onResume();sync();}
    @Override protected void onStop(){DictationService.refresh=null;super.onStop();}
}
