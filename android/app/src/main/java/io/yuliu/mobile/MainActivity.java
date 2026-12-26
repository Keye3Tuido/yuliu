package io.yuliu.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.File;
import java.util.ArrayList;
import java.util.List;
import static android.view.ViewGroup.LayoutParams.*;
import static io.yuliu.mobile.Ui.*;

public final class MainActivity extends Activity {
    private static final String[] SECTIONS = {"实时听写", "模型与修正", "设置"};
    private int section;
    private TextView start;
    private boolean wide;
    private final List<Runnable> bindings = new ArrayList<>();

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        library=new ModelLibrary(this);
        if(state!=null) { importKind=state.getString("kind"); importName=state.getString("label"); }
        if (state != null) section = state.getInt("page");
        wide = getResources().getConfiguration().screenWidthDp >= 800;
        display();
    }

    @Override protected void onSaveInstanceState(Bundle b) {
        b.putString("kind",importKind); b.putString("label",importName); b.putInt("page", section); super.onSaveInstanceState(b);
    }

    private LinearLayout box(boolean horizontal) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(horizontal ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        if (horizontal) row.setGravity(Gravity.CENTER_VERTICAL);
        return row;
    }

    private void add(LinearLayout parent, View v, int space, boolean expand) {
        LinearLayout.LayoutParams p = expand ? new LinearLayout.LayoutParams(0, WRAP_CONTENT, 1)
                : new LinearLayout.LayoutParams(parent.getOrientation() == LinearLayout.VERTICAL ? MATCH_PARENT : WRAP_CONTENT, WRAP_CONTENT);
        if (parent.getOrientation() == LinearLayout.VERTICAL) p.topMargin = dp(this, space);
        else p.setMarginStart(dp(this, space));
        parent.addView(v, p);
    }

    private TextView text(LinearLayout p, String s, int size, int color, boolean bold, int gap) {
        TextView t = label(this, s, size, color, bold); add(p, t, gap, false); return t;
    }

    private LinearLayout panel(LinearLayout p, boolean horizontal, boolean expand, int space) {
        LinearLayout card = box(horizontal);
        int inset = dp(this, wide ? 22 : 16); card.setPadding(inset, inset, inset, inset);
        card.setBackground(fill(this, PANEL, 16, BORDER)); add(p, card, space, expand);
        return card;
    }

    private void display() {
        bindings.clear();
        LinearLayout frame = box(wide); frame.setBackgroundColor(BG);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        frame.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT < 30) return insets;
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        LinearLayout nav = box(false); nav.setBackgroundColor(SIDEBAR);
        int ni = dp(this, wide ? 20 : 12); nav.setPadding(ni, ni, ni, ni);
        frame.addView(nav, wide ? dp(this, 216) : MATCH_PARENT, wide ? MATCH_PARENT : WRAP_CONTENT);
        LinearLayout brand = box(true); add(nav, brand, 0, false);
        brand.addView(logo(this), dp(this, 54), dp(this, 54));
        LinearLayout names = box(false); add(brand, names, 8, true);
        text(names, "语流", 23, TEXT, true, 0);
        text(names, "YULIU · 语音输入", 11, MUTED, false, 1);
        LinearLayout menu = box(!wide); add(nav, menu, wide ? 32 : 10, false);
        for (int i = 0; i < SECTIONS.length; i++) {
            int page = i;
            TextView tab = action(this, SECTIONS[i], v -> { if (section != page) { section = page; display(); } });
            tab.setTextColor(section == i ? TEXT : MUTED); tab.setSelected(section == i);
            tab.setBackground(section == i ? fill(this, PANEL2, 10, BORDER2) : null);
            tab.setGravity(wide ? Gravity.CENTER_VERTICAL | Gravity.START : Gravity.CENTER);
            if (!wide) tab.setPadding(dp(this, 3), 0, dp(this, 3), 0);
            add(menu, tab, wide ? 7 : 0, !wide);
        }
        if (wide) {
            nav.addView(new Space(this), new LinearLayout.LayoutParams(1, 0, 1));
            text(nav, "录音不落盘\n默认本地运行\n无账号 · 无遥测", 12, DIM, false, 12);
        }
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        frame.addView(scroll, new LinearLayout.LayoutParams(wide ? 0 : MATCH_PARENT, wide ? MATCH_PARENT : 0, 1));
        LinearLayout page = box(false); int m = dp(this, wide ? 34 : 16);
        page.setPadding(m, m, m, m); scroll.addView(page, MATCH_PARENT, WRAP_CONTENT);
        LinearLayout header = box(true); add(page, header, 0, false);
        add(header, label(this, SECTIONS[section], 26, TEXT, true), 0, true);
        TextView badge = label(this, "", 12, MUTED, false);
        badge.setPadding(dp(this, 12), dp(this, 4), dp(this, 12), dp(this, 4));
        badge.setBackground(fill(this, PANEL2, 12, BORDER2)); add(header, badge, 6, false);
        bindings.add(() -> badge.setText(live() ? "待命中" : "未开启"));
        if (section == 0) home(page);
        else if (section == 1) models(page);
        else preferences(page);
        setContentView(frame); sync();
    }

    private void home(LinearLayout page) {
        text(page, "说到，字就到。本地与服务模型可独立切换。", 13, MUTED, false, 4);
        LinearLayout hero = panel(page, wide, false, 16);
        int size = dp(this, wide ? 112 : 88);
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(size, size);
        layout.gravity = Gravity.CENTER; hero.addView(logo(this), layout);
        LinearLayout body = box(false); add(hero, body, wide ? 20 : 6, wide);
        TextView title = text(body, "", 24, TEXT, true, 0);
        TextView help = text(body, "", 15, MUTED, false, 8);
        LinearLayout keys = box(wide); add(body, keys, 14, false);
        gesture(keys, "轻点图标", "按一次开始 · 再按一次停止");
        gesture(keys, "按住说话", "按住说话 · 松开停止");
        text(body, "焦点离开原输入框时停止，不写入其他位置。", 12, MUTED, false, 10);
        LinearLayout lower = box(wide); add(page, lower, 16, false);
        LinearLayout access = panel(lower, false, wide, 0);
        text(access, "听写控制", 16, TEXT, true, 0);
        start = action(this, "", v -> toggle());
        start.setBackground(fill(this, ACCENT, 10, 0)); start.setTextColor(ACCENT_DARK); add(access, start, 14, false);
        TextView input = action(this, "", v -> setup()); add(access, input, 10, false);
        LinearLayout current = panel(lower, false, wide, wide ? 12 : 14);
        text(current, "此刻的状态", 16, TEXT, true, 0);
        TextView mic = state(current, "麦克风"), engine = state(current, "语音识别"), link = state(current, "直接输入");
        state(current, "智能修正").setText(library.title(ModelLibrary.FIX));
        state(current, "网络").setText(library.traffic());
        bindings.add(() -> {
            boolean overlay = Settings.canDrawOverlays(this), audio = allowed(Manifest.permission.RECORD_AUDIO);
            boolean direct = connected();
            title.setText(live() && DictationService.active.listening() ? "正在听写" : !direct ? "设置直接输入" : "准备好听写了");
            help.setText(!direct ? "首次使用先设置直接输入，再点选目标输入框。" :
                    "在任意应用的输入框中停好光标，然后操作悬浮图标。");
            start.setEnabled(live() || ModelFiles.running==null);
            start.setText(live() ? "关闭待命" : !direct ? "设置直接输入" : !overlay ? "允许悬浮窗" : !audio ? "允许麦克风" : "开启悬浮听写");
            input.setVisibility(direct ? View.VISIBLE : View.GONE);
            input.setText("管理直接输入");
            mic.setText(!audio ? "未授权" : live() && DictationService.active.listening() ? "正在听写" : "关闭");
            engine.setText(library.title(ModelLibrary.ASR)+(loaded()?" · 已就绪":live()?" · 加载中":""));
            link.setText(direct ? "已启用" : "未启用");
        });
        TextView foot = text(page, "", 13, MUTED, false, 20);
        bindings.add(() -> foot.setText(DictationService.IDLE.equals(DictationService.status) ? "随时可以开始听写。" : DictationService.status));
    }

    private void gesture(LinearLayout parent, String key, String hint) {
        LinearLayout box = box(false); box.setBackground(fill(this, INSET, 12, BORDER2));
        int p = dp(this, 14); box.setPadding(p, p, p, p);
        text(box, key, 16, ACCENT, true, 0); text(box, hint, 12, MUTED, false, 6);
        add(parent, box, parent.getChildCount() == 0 ? 0 : 10, wide);
    }

    private TextView state(LinearLayout p, String label) {
        LinearLayout row = box(true); add(p, row, 11, false);
        add(row, label(this, label, 13, MUTED, false), 0, true);
        return text(row, "", 13, TEXT, false, 6);
    }

    private ModelLibrary library;
    private String importKind, importName;
    private void models(LinearLayout page) {
        text(page,"识别负责听写，修正负责校对。可分别选择本地文件、下载地址或兼容服务。",14,MUTED,false,6);
        text(page,library.traffic(),14,ACCENT,true,8);
        TextView status=text(page,"",14,TEXT,false,8);
        TextView cancel=action(this,"取消下载或导入",v->{ ModelFiles task=ModelFiles.running; if(task!=null)task.cancel(); });
        add(page,cancel,8,false);
        bindings.add(()->{
            status.setText(ModelFiles.progress);
            cancel.setVisibility(ModelFiles.running==null ? View.GONE : View.VISIBLE);
        });
        if (live()) add(page,action(this,"关闭待命后配置模型",v->stopService(new Intent(this,DictationService.class))),10,false);
        for (String kind : new String[]{ModelLibrary.ASR,ModelLibrary.FIX}) {
            boolean speech=kind.equals(ModelLibrary.ASR);
            LinearLayout card=panel(page,false,false,16);
            text(card,speech?"语音识别模型":"智能修正模型",19,TEXT,true,0);
            String active=library.selected(kind);
            text(card,"当前 · "+library.title(kind),15,ACCENT,true,10);
            text(card,speech?"内置模型可直接听写，也可单独下载或导入其他模型。":"关闭时直接写入识别原文。启用后会在松手或结束听写时校对一次。",13,MUTED,false,7);
            for (String id : library.ids(kind)) {
                boolean official=id.equals(ModelLibrary.DEFAULT), ready=library.ready(kind,id);
                org.json.JSONObject meta=library.get(id);
                LinearLayout item=box(false); add(card,item,12,false);
                int pad=dp(this,12); item.setPadding(pad,pad,pad,pad);
                item.setBackground(fill(this,INSET,12,id.equals(active)?ACCENT:BORDER));
                String name=official ? library.spec(kind).optString("title") : meta.optString("name");
                text(item,name,15,TEXT,true,0);
                String info=official ? speech?"169 MB · 内置 · SHA-256":"580 MB · GGUF · "+(ready?"已下载":"未下载")
                        : meta.has("endpoint") ? "兼容服务 · "+meta.optString("model")+" · "+android.net.Uri.parse(meta.optString("endpoint")).getHost()
                        : meta.optString("origin")+" · "+meta.optLong("bytes")/1000000+" MB";
                text(item,(active.equals(id)?"已选用   ":"")+info,13,MUTED,false,6);
                LinearLayout row=box(true);add(item,row,10,false);
                if (ready && !active.equals(id)) add(row,action(this,"使用",v->choose(kind,id)),0,true);
                if (official) add(row,action(this,speech?"重新下载":ready?"重新下载":"下载并启用",v->transfer(kind,name,"",null,true)),0,true);
                if (meta.has("endpoint")) add(row,action(this,"编辑",v->editCard(kind,id,2)),6,true);
                if (!active.equals(id) && (!official || ready && !speech)) add(row,action(this,"删除",v->removeModel(kind,id)),6,true);
            }
            LinearLayout controls=box(true);add(card,controls,12,false);
            add(controls,action(this,"＋ 添加卡片",v->sources(kind)),0,true);
            if (!speech && !active.equals(ModelLibrary.OFF)) add(controls,action(this,"关闭修正",v->choose(kind,ModelLibrary.OFF)),8,true);
        }
        text(page,"默认模型下载后逐文件核对 SHA-256。只导入可信来源；仅选择服务地址后才会发送对应的语音或文字。",13,MUTED,false,16);
    }

    private boolean wasInstalling;
    private void modelRefresh() {
        boolean busy=ModelFiles.running!=null;
        if (!busy && section==1 && wasInstalling) display(); else sync();
        wasInstalling=busy;
    }
    private void hint(String s) { Toast.makeText(this,s,Toast.LENGTH_LONG).show(); }
    private boolean editable() {
        if (live()) hint("请先关闭待命，再调整模型");
        else if (ModelFiles.running!=null) hint("请等待当前任务完成，或先取消");
        else return true;
        return false;
    }
    private void choose(String kind,String id) {
        if (!editable()) return;
        Runnable activate=()->{
            if (!editable()) return;
            try {library.select(kind,id); ModelFiles.progress="";display();}
            catch(IllegalStateException bad){hint(bad.getMessage());}
        };
        if (library.get(id).has("endpoint")) confirmService(kind,library.get(id).optString("endpoint"),activate);
        else activate.run();
    }
    private void confirmService(String kind,String endpoint,Runnable action) {
        new AlertDialog.Builder(this).setTitle("启用外部服务？")
            .setMessage((kind.equals(ModelLibrary.ASR)?"本段语音将发往":"识别文字将发往")+endpoint+"。只使用你信任的服务。")
            .setPositiveButton("启用",(d,w)->action.run()).setNegativeButton("取消",null).show();
    }
    private void removeModel(String kind,String id) {
        if (!editable()) return;
        new AlertDialog.Builder(this).setTitle("删除此配置和应用内的副本？").setMessage("不会修改导入的源文件。")
            .setNegativeButton("取消",null).setPositiveButton("删除",(d,w)->{
                if (!editable()) return;
                try {library.remove(kind,id); ModelFiles.progress="";display();}catch(Exception e){hint("请先切换到其他模型");}
            }).show();
    }
    private void transfer(String kind,String name,String url,Uri uri,boolean official) {
        if (!editable()) return;
        Runnable startTransfer=()->{if(!ModelFiles.begin(new ModelFiles(library,kind),name,url,uri,official)) hint("已有任务进行中，请先关闭待命");};
        if (uri!=null) { startTransfer.run();return; }
        new AlertDialog.Builder(this).setTitle("下载并启用？").setMessage(name+"\n"+(official ? (kind.equals(ModelLibrary.ASR)?"约 169 MB":"约 580 MB")+"，使用桌面源和固定 SHA-256 校验。":"只从可信服务器获取自定义权重，无法用默认摘要确认来源。")+"下载时请保持应用在前台。")
            .setPositiveButton("下载",(d,w)->startTransfer.run()).setNegativeButton("取消",null).show();
    }
    private void sources(String kind) {
        if(!editable())return;
        new AlertDialog.Builder(this).setTitle("添加模型卡片").setItems(new String[]{"URL 下载模型","本地模型","服务地址"},
            (dialog,index)->editCard(kind,"",index)).show();
    }
    private EditText inputField(LinearLayout p,String title,String value,boolean secret) {
        text(p,title,13,MUTED,false,12);
        EditText field=new EditText(this);field.setTextColor(TEXT);field.setTextSize(15);field.setSingleLine(true);
        if (secret) {field.setSaveEnabled(false);field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
            field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);}
        field.setText(value);add(p,field,3,false);return field;
    }
    private void editCard(String kind,String id,int source) {
        boolean speech=ModelLibrary.ASR.equals(kind), remote=source==2;
        org.json.JSONObject meta=library.get(id);
        ScrollView scroll=new ScrollView(this);LinearLayout form=box(false);scroll.addView(form);
        int m=dp(this,20);form.setPadding(m,0,m,m);
        EditText name=inputField(form,"卡片名称",meta.optString("name"),false);
        EditText url=source==1 ? null : inputField(form,remote ? "兼容服务根地址（含 /v1）" : "HTTPS 下载地址",meta.optString("endpoint"),false);
        EditText model=remote ? inputField(form,"模型 ID",meta.optString("model"),false):null;
        EditText key=remote ? inputField(form,id.isEmpty()?"API Key（可选）":"API Key（留空保留原密钥，更换地址将清除）","",true):null;
        String example=speech ? "/audio/transcriptions · 将发送录音" : "/chat/completions · 将发送转写文字";
        text(form,remote?"仅在选用后调用。"+example+"。支持 HTTPS 和本机回环地址。":speech?"流式 Zipformer Transducer · ZIP 需包含 "+componentNames(kind)+(source==0?"。也可填以 / 结尾的模型目录。":"。") : "请选择兼容 Qwen ChatML 的单文件 GGUF。建议 0.8B Q4，小内存平板不宜导入大模型。",13,MUTED,false,10);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(remote?"服务地址":source==1?"本地模型":"下载模型").setView(scroll)
            .setPositiveButton(remote?"保存并启用":source==1?"选择文件":"下载",null).setNegativeButton("取消",null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if(!editable())return;
            String label=name.getText().toString().trim();
            if(label.isEmpty() || label.length()>70){name.setError("请填写简短名称");return;}
            if (source==1) {
                importKind=kind; importName=label;
                Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                try {startActivityForResult(pick,91);dialog.dismiss();}catch(ActivityNotFoundException e){hint("没有可用的文件选择器");}
                return;
            }
            String address=url.getText().toString().trim();
            try { ModelNetwork.validate(address); } catch (Exception e) {url.setError("使用 HTTPS 或 http://127.0.0.1");return;}
            if (!remote) {dialog.dismiss(); transfer(kind,label,address,null,false);return;}
            String base=address.replaceAll("/+$","");
            String modelId=model.getText().toString().trim();
            if (!modelId.matches("[a-zA-Z0-9._:/@+-]{1,180}")){model.setError("请填写有效模型 ID");return;}
            if (android.net.Uri.parse(base).getQuery()!=null) {url.setError("请只填根地址，不带查询参数");return;}
            if (!base.endsWith("/v1")) base+="/v1";
            final String endpoint=base;
            confirmService(kind,endpoint,()->{
                if (!editable())return;
                try {
                    String token=key.getText().toString().trim();
                    String sealed=token.isEmpty() && endpoint.equals(meta.optString("endpoint")) ? meta.optString("credential") : ServiceKey.seal(endpoint,token);
                    String card=id.isEmpty()?ModelLibrary.fresh():id;
                    library.save(card,new org.json.JSONObject().put("name",label).put("kind",kind).put("model",modelId).put("endpoint",endpoint).put("credential",sealed));
                    library.select(kind,card); dialog.dismiss(); ModelFiles.progress=""; display();
                } catch(Exception bad){hint("请检查密钥格式及系统密钥库");}
            });
        });
    }
    private String componentNames(String kind) {
        List<String> names = new ArrayList<>();
        for(int i=0;i<library.parts(kind).length();i++) names.add(library.parts(kind).optJSONObject(i).optString("name"));
        return String.join("、",names);
    }
    @Override public void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if (request==91 && result==RESULT_OK && data!=null && data.getData()!=null && importKind!=null && "content".equals(data.getData().getScheme()))
            transfer(importKind,importName,"",data.getData(),false);
    }


    private void preferences(LinearLayout page) {
        text(page, "麦克风、悬浮窗与输入权限。", 13, MUTED, false, 5);
        LinearLayout input = panel(page, false, false, 16);
        text(input, "直接输入", 18, TEXT, true, 0);
        if (Build.VERSION.SDK_INT >= 33) {
            text(input, "保留原键盘：在系统无障碍设置中启用「语流 · 直接输入」。该服务只提交本段文字，不读取窗口内容。", 14, MUTED, false, 10);
            add(input, action(this, "打开无障碍设置", v -> directSettings()), 10, false);
        }
        text(input, (Build.VERSION.SDK_INT >= 33 ? "也可" : "请") + "在系统键盘设置启用「语流 · 语音输入法」，在输入框中切换到它。", 14, MUTED, false, 10);
        add(input, action(this, "管理输入法", v -> system(Settings.ACTION_INPUT_METHOD_SETTINGS)), 10, false);
        add(input, action(this, "选择输入法", v -> getSystemService(InputMethodManager.class).showInputMethodPicker()), 8, false);
        LinearLayout perm = panel(page, false, false, 14);
        text(perm, "听写权限", 18, TEXT, true, 0);
        permission(perm, "悬浮窗", () -> Settings.canDrawOverlays(this), v -> openSettings(Settings.ACTION_MANAGE_OVERLAY_PERMISSION));
        permission(perm, "麦克风", () -> allowed(Manifest.permission.RECORD_AUDIO), v -> ask(Manifest.permission.RECORD_AUDIO, 31));
        if (Build.VERSION.SDK_INT >= 33) permission(perm, "通知（可选）",
                () -> allowed(Manifest.permission.POST_NOTIFICATIONS), v -> ask(Manifest.permission.POST_NOTIFICATIONS, 32));
    }

    private void permission(LinearLayout parent, String name, java.util.function.BooleanSupplier enabled, View.OnClickListener open) {
        LinearLayout row = box(true); add(parent, row, 10, false);
        add(row, label(this, name, 15, TEXT, false), 0, true);
        TextView button = action(this, "", open); add(row, button, 6, false);
        bindings.add(() -> button.setText(enabled.getAsBoolean() ? "已允许" : "去开启"));
    }

    private boolean connected() {
        if (Build.VERSION.SDK_INT >= 33 && DirectInput.connected) return true;
        String id = Settings.Secure.getString(getContentResolver(), Settings.Secure.DEFAULT_INPUT_METHOD);
        return new ComponentName(this, VoiceKeyboard.class).equals(id == null ? null : ComponentName.unflattenFromString(id));
    }

    private void setup() { section = 2; display(); }
    private void directSettings() {
        new AlertDialog.Builder(this).setTitle("使用当前键盘直接输入")
                .setMessage("开启后，语流可在你触发听写时向当前输入框写字。服务不读取屏幕或剪贴板。若不想授权，请改用语音输入法。")
                .setPositiveButton("去系统设置", (d, w) -> system(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                .setNegativeButton("取消", null).show();
    }
    private void system(String action) {
        try { startActivity(new Intent(action)); }
        catch (ActivityNotFoundException e) { Toast.makeText(this, "请在系统设置中手动打开", Toast.LENGTH_SHORT).show(); }
    }

    private static boolean live(){return DictationService.active!=null;}
    private boolean allowed(String p){return checkSelfPermission(p)==PackageManager.PERMISSION_GRANTED;}
    private boolean loaded() { return live() && DictationService.active.isLoaded(); }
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
        if (ModelFiles.running!=null) { hint("请等待模型安装完成"); return; }
        if (!connected()) { setup(); return; }
        if (!Settings.canDrawOverlays(this)) {openSettings(Settings.ACTION_MANAGE_OVERLAY_PERMISSION);return;}
        if (!allowed(Manifest.permission.RECORD_AUDIO)) {ask(Manifest.permission.RECORD_AUDIO,31);return;}
        try {
            startForegroundService(new Intent(this,DictationService.class));
            start.setEnabled(false); start.setText("正在启动…");
        } catch (RuntimeException e) {Toast.makeText(this,"请在前台重试并检查系统权限",Toast.LENGTH_LONG).show();sync();}
    }

    private void sync() {
        if (live() && !DictationService.canRecord(this)) stopService(new Intent(this, DictationService.class));
        for (Runnable binding : bindings) binding.run();
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] grants) {
        super.onRequestPermissionsResult(code, p, grants); sync();
    }
    @Override protected void onStart() { super.onStart(); wasInstalling=true; ModelFiles.refresh=this::modelRefresh; DictationService.refresh = this::sync; modelRefresh(); }
    @Override protected void onResume() { super.onResume(); sync(); }
    @Override protected void onStop() { ModelFiles.refresh=null; DictationService.refresh = null; super.onStop(); }
}
