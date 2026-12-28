package io.yuliu.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.util.ArrayList;
import java.util.List;
import io.yuliu.mobile.ModelCardSettings.Mode;
import static android.view.ViewGroup.LayoutParams.*;
import static io.yuliu.mobile.Ui.*;

public final class MainActivity extends Activity {
    private static final String[] SECTIONS = {"实时听写", "模型与修正", "设置"};
    private int section;
    private TextView start;
    private boolean wide;
    private boolean checkingUpdate;
    private final List<Runnable> bindings = new ArrayList<>();
    private final List<Runnable> transferBindings = new ArrayList<>();
    private final Handler progressUi = new Handler(Looper.getMainLooper());
    private final Runnable tick = this::updateTransfer;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        library=new ModelLibrary(this);
        ModelFiles.prepareOnce(library);
        if (state != null) section = state.getInt("page");
        wide = getResources().getConfiguration().screenWidthDp >= 800;
        display();
    }

    @Override protected void onSaveInstanceState(Bundle b) {
        b.putInt("page", section); super.onSaveInstanceState(b);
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
        transferBindings.clear();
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
        LinearLayout content=box(false);
        frame.addView(content,new LinearLayout.LayoutParams(wide ? 0 : MATCH_PARENT, wide ? MATCH_PARENT : 0,1));
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        content.addView(scroll,new LinearLayout.LayoutParams(MATCH_PARENT,0,1));
        LinearLayout page = box(false); int m = dp(this, wide ? 34 : 16);
        page.setPadding(m, m, m, m); scroll.addView(page, MATCH_PARENT, WRAP_CONTENT);
        LinearLayout header = box(true); add(page, header, 0, false);
        add(header, label(this, SECTIONS[section], 26, TEXT, true), 0, true);
        TextView badge = label(this, "", 12, MUTED, false);
        badge.setPadding(dp(this, 12), dp(this, 4), dp(this, 12), dp(this, 4));
        badge.setBackground(fill(this, PANEL2, 12, BORDER2)); add(header, badge, 6, false);
        bindings.add(() -> badge.setText(ModelFiles.running!=null || DictationService.starting || live() && !loaded()
                ? "准备中" : !live() ? "未开启" : inputState!=HomeState.Input.CONNECTED ? "输入未连接" : "已开启"));
        if (section == 0) home(page);
        else if (section == 1) models(page);
        else preferences(page);
        transferBar(content);
        setContentView(frame); sync(); updateTransfer();
    }

    private void home(LinearLayout page) {
        LinearLayout hero = panel(page, wide, false, 16);
        int size = dp(this, wide ? 112 : 88);
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(size, size);
        layout.gravity = Gravity.CENTER; hero.addView(logo(this), layout);
        LinearLayout body = box(false); add(hero, body, wide ? 20 : 6, wide);
        TextView title = text(body, "", 24, TEXT, true, 0);
        TextView help = text(body, "", 15, MUTED, false, 8);
        LinearLayout keys = box(wide); add(body, keys, 14, false);
        gesture(keys, "轻点图标", "轻点后等图标亮起再开口，再点一次结束");
        gesture(keys, "按住说话", "按住约 330 毫秒，等图标亮起再开口，松手结束");
        TextView note = text(body, "焦点离开原输入框时停止，不写入其他位置。", 12, MUTED, false, 10);
        LinearLayout lower = box(wide); add(page, lower, 16, false);
        LinearLayout access = panel(lower, false, wide, 0);
        text(access, "听写控制", 16, TEXT, true, 0);
        start = action(this, "", v -> toggle());
        start.setBackground(fill(this, ACCENT, 10, 0)); start.setTextColor(ACCENT_DARK); add(access, start, 14, false);
        TextView input = action(this, "", v -> setup()); add(access, input, 10, false);
        LinearLayout current = panel(lower, false, wide, wide ? 12 : 14);
        text(current, "此刻的状态", 16, TEXT, true, 0);
        TextView mic = state(current, "麦克风"), engine = state(current, "语音识别"), link = state(current, Build.VERSION.SDK_INT>=33 ? "直接输入" : "语音输入法");
        TextView correction=state(current,"智能修正"), traffic=state(current,"网络");
        TextView foot = text(page, "", 14, MUTED, false, 16);
        TextView reason = text(access,"",14,ACCENT,true,8);
        reason.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        bindings.add(() -> {
            boolean overlay = Settings.canDrawOverlays(this), audio = allowed(Manifest.permission.RECORD_AUDIO);
            boolean direct=inputState==HomeState.Input.CONNECTED;
            ModelFiles transfer=ModelFiles.running;
            boolean preparing=transfer!=null && transfer.automatic;
            boolean clipboard=Build.VERSION.SDK_INT>=33 && (inputState!=HomeState.Input.CONNECTED
                    || (live() && DictationService.active.clipboardUtterance()));
            note.setText(clipboard ? "识别结束后自动复制到剪贴板，不会自动写入当前输入框。" : "焦点离开原输入框时停止，不写入其他位置。");
            HomeState state=HomeState.resolve(transfer!=null,DictationService.starting,inputState,overlay,audio,
                    library.ready(ModelLibrary.ASR,library.selected(ModelLibrary.ASR)),DictationService.modelFailed,
                    live() ? DictationService.active.homeState() : null,clipboard);
            String message=preparing ? "正在离线解压内置模型，请等待底部任务完成或取消后重试。"
                    : state==HomeState.LOADING ? DictationService.status : state.help;
            title.setText(state==HomeState.CLIPBOARD && inputState==HomeState.Input.WAITING ? "无障碍等待连接" : state.title); help.setText(message);
            keys.setVisibility(state==HomeState.READY || state==HomeState.CLIPBOARD_READY ? View.VISIBLE : View.GONE);
            boolean waiting=state==HomeState.TRANSFER || state==HomeState.STARTING;
            start.setEnabled(!waiting || preparing); start.setAlpha(waiting ? 0.6f : 1f);
            start.setText(live() && state!=HomeState.LOADING ? "关闭待命" : state.action);
            boolean explain=waiting || state==HomeState.LOADING || state==HomeState.MISSING || state==HomeState.FAILED;
            reason.setVisibility(explain ? View.VISIBLE : View.GONE);
            reason.setText(message);
            input.setVisibility(!direct && live() ? View.VISIBLE : View.GONE);
            input.setText(Build.VERSION.SDK_INT>=33 ? "查看直接输入" : "管理输入法");
            mic.setText(!audio ? "未授权" : live() && DictationService.active.listening() ? "正在听写" : "关闭");
            String detail=loaded() ? "已加载" : state==HomeState.MISSING ? "缺少文件" : state==HomeState.FAILED ? "加载失败"
                    : state==HomeState.LOADING ? "加载中" : "未加载";
            engine.setText(library.title(ModelLibrary.ASR)+" · "+detail);
            correction.setText(library.title(ModelLibrary.FIX)); traffic.setText(library.traffic());
            link.setText(direct ? "已连接" : inputState==HomeState.Input.WAITING ? "已开启，等待连接"
                    : inputState==HomeState.Input.UNKNOWN ? "未连接" : inputState==HomeState.Input.LEGACY ? "未选用" : "未开启");
            foot.setVisibility(live() && loaded() ? View.VISIBLE : View.GONE);
            foot.setText(DictationService.status);
        });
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

    // Outside the ScrollView: the action and its feedback stay together even on small phones.
    private void transferBar(LinearLayout content) {
        LinearLayout strip=box(true);
        int pad=dp(this,12);
        strip.setPadding(pad,pad,pad,pad);
        strip.setBackground(fill(this,PANEL,0,ACCENT));
        add(content,strip,0,false);
        LinearLayout body=box(false); add(strip,body,0,true);
        TextView title=text(body,"",16,ACCENT,true,0);
        TextView detail=text(body,"",13,TEXT,false,4);
        ProgressBar bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        android.content.res.ColorStateList tint=android.content.res.ColorStateList.valueOf(ACCENT);
        bar.setProgressTintList(tint); bar.setIndeterminateTintList(tint);
        bar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(BORDER2));
        bar.setScaleY(2f); add(body,bar,6,false);
        TextView cancel=action(this,"取消",v->{
            ModelFiles task=ModelFiles.running;
            if (task!=null) task.cancel(); else ModelFiles.progress="";
            modelRefresh();
        });
        add(strip,cancel,10,false);
        transferBindings.add(()->{
            ModelFiles task=ModelFiles.running;
            boolean busy=task!=null;
            strip.setVisibility(busy || !ModelFiles.progress.isEmpty() ? View.VISIBLE : View.GONE);
            cancel.setEnabled(!busy || !task.cancelling());
            cancel.setText(busy ? "取消" : "关闭");
            bar.setVisibility(busy ? View.VISIBLE : View.GONE);
            detail.setVisibility(busy ? View.VISIBLE : View.GONE);
            if (!busy) {
                title.setTextColor(ModelFiles.progress.startsWith("未完成") ? 0xffffb489 : ACCENT);
                title.setText(ModelFiles.progress);
                return;
            }
            int percent=task.meter.percent();
            title.setTextColor(ACCENT);
            String group=task.automatic ? "首次离线准备" : task.speech ? "语音识别" : "智能修正";
            title.setText(group+" · "+task.meter.phase()+(percent<0 ? "…" : "  "+percent+"%"));
            detail.setText(task.automatic && percent<0 && !task.cancelling() ? "读取安装包并校验文件，无需联网"
                    : task.meter.detail(System.nanoTime()/1_000_000));
            bar.setIndeterminate(percent<0);
            if (percent>=0) bar.setProgress(percent);
        });
    }

    private void unpackButton(LinearLayout row,String kind,String name) {
        String idle="离线解压";
        TextView button=action(this,idle,v->{
            if (!editable()) return;
            if (ModelFiles.begin(new ModelFiles(library,kind,true),name,"",null,true)) modelRefresh();
            else hint("请先关闭待命或等待当前任务完成");
        });
        add(row,button,0,true);
        transferBindings.add(()->{
            ModelFiles task=ModelFiles.running;
            boolean own=task!=null && !task.automatic && task.officialDownload && task.kind.equals(kind);
            button.setEnabled(task==null);
            button.setAlpha(task==null || own ? 1f : 0.5f);
            button.setTextColor(own ? ACCENT : TEXT);
            if (!own) { button.setText(idle); return; }
            int percent=task.meter.percent();
            button.setText(task.meter.phase()+(percent<0 ? "…" : " "+percent+"%"));
        });
    }

    private ModelLibrary library;
    private void models(LinearLayout page) {
        text(page,"语音识别二选一；文字校对模型固定。",14,MUTED,false,6);
        text(page,library.traffic(),14,ACCENT,true,8);
        if (live()) add(page,action(this,"关闭待命后配置模型",v->stopService(new Intent(this,DictationService.class))),10,false);
        for (String kind : new String[]{ModelLibrary.ASR,ModelLibrary.FIX}) {
            boolean speech=kind.equals(ModelLibrary.ASR);
            LinearLayout card=panel(page,false,false,16);
            text(card,speech?"语音识别模型":"智能修正模型",19,TEXT,true,0);
            String active=library.selected(kind);
            text(card,"当前 · "+library.title(kind),15,ACCENT,true,10);
            boolean dual=speech && library.dual();
            if (speech) {
                text(card,"语音识别可在 X-ASR 与 SenseVoiceSmall 中选一个。",13,MUTED,false,7);
            } else text(card,"文字校对模型固定，不提供模型或提示词配置。",13,MUTED,false,7);
            for (String id : library.ids(kind)) {
                boolean ready=library.ready(kind,id);
                boolean sense=ModelLibrary.SENSE.equals(id);
                boolean selected=active.equals(id) || dual && sense;
                LinearLayout item=box(false); add(card,item,12,false);
                int pad=dp(this,12); item.setPadding(pad,pad,pad,pad);
                item.setBackground(fill(this,INSET,12,selected?ACCENT:BORDER));
                String name=sense ? "SenseVoiceSmall · 五语" : library.spec(kind).optString("title");
                text(item,name,15,TEXT,true,0);
                String source=sense ? "FunAudioLLM/SenseVoiceSmall（阿里巴巴 FunASR） · k2-fsa/sherpa-onnx INT8 转换（2024-07-17）"
                        : speech ? "Gilgamesh-J/X-ASR · lorneluo 发布的 sherpa-onnx INT8 版"
                        : "Qwen/Qwen3.5-0.8B · bartowski/Qwen_Qwen3.5-0.8B-GGUF（Q4_K_M）";
                text(item,"模型来源 · "+source,13,MUTED,false,6);
                String info=sense ? "约 240 MB · 内置 · 支持五种语言 · 长语音分段识别" : speech ? "169 MB · 内置 · 支持实时连续输入"
                        : "580 MB · 内置 · "+(ready?"已解压":"无需联网，启用需约 580 MB 空间");
                String role=!selected ? "" : "已选用 · ";
                text(item,role+info,13,selected?ACCENT:MUTED,selected,6);
                cardDetails(item,kind,id);
                if (speech && !selected) {
                    add(item,action(this,"仅用此模型",v->choose(()->library.select(kind,id))),10,false);
                } else if (!speech && !ready) {
                    LinearLayout row=box(true); add(item,row,10,false);
                    unpackButton(row,kind,name);
                }
            }
        }
    }

    private void cardDetails(LinearLayout item,String kind,String id) {
        boolean speech=ModelLibrary.ASR.equals(kind);
        String builtIn=speech && ModelLibrary.SENSE.equals(id)
                ? "支持语言：普通话、英语、粤语、日语、韩语 · 长语音分段识别"
                : speech
                ? "支持语言：普通话、英语 · 流式输入：实时连续识别"
                : "Qwen3.5 0.8B · 固定校对：错字、漏词、重复词和标点。";
        text(item,builtIn,13,ACCENT,true,6);
        if (speech) return;
    }

    private EditText multiline(LinearLayout form,String title,String value,int rows) {
        text(form,title,13,MUTED,false,10);
        EditText field=new EditText(this); field.setTextColor(TEXT); field.setTextSize(15);
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        field.setGravity(Gravity.TOP|Gravity.START); field.setMinLines(rows); field.setMaxLines(7);
        field.setText(value); add(form,field,3,false);
        return field;
    }

    private void editPrompt() {
        if (!editable()) return;
        ModelCardSettings saved=library.settings(ModelLibrary.FIX,ModelLibrary.DEFAULT);
        ScrollView scroll=new ScrollView(this); LinearLayout form=box(false); scroll.addView(form);
        int m=dp(this,20); form.setPadding(m,0,m,m);
        TemplateFields template=new TemplateFields(form,saved);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Qwen 整理模板").setView(scroll)
                .setPositiveButton("保存",null).setNegativeButton("取消",null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if (!editable()) return;
            ModelCardSettings settings=template.read(saved);
            if (settings==null) return;
            library.saveSettings(ModelLibrary.FIX,ModelLibrary.DEFAULT,settings);
            dialog.dismiss(); display();
        });
    }

    private EditText inputField(LinearLayout p,String title,String value) {
        text(p,title,13,MUTED,false,12);
        EditText field=new EditText(this);field.setTextColor(TEXT);field.setTextSize(15);field.setSingleLine(true);
        field.setText(value);add(p,field,3,false);return field;
    }

    private final class TemplateFields {
        private final RadioGroup choices=new RadioGroup(MainActivity.this);
        private final EditText target,custom;

        TemplateFields(LinearLayout form,ModelCardSettings saved) {
            text(form,"整理模板 · 只对这张卡生效",15,TEXT,true,14);
            add(form,choices,4,false);
            int checked=View.NO_ID;
            for (Mode mode:Mode.values()) {
                RadioButton button=new RadioButton(MainActivity.this);
                button.setId(View.generateViewId()); button.setTag(mode);
                button.setText(mode.label); button.setTextColor(TEXT);
                choices.addView(button,MATCH_PARENT,WRAP_CONTENT);
                if (mode==saved.mode) checked=button.getId();
            }
            TextView help=text(form,"",13,MUTED,false,4);
            LinearLayout translation=box(false); add(form,translation,0,false);
            target=inputField(translation,"目标语言（可直接输入，如 zh-CN）",saved.language);
            String[] languages={"中文","英语","日语","韩语","法语","德语","西班牙语","葡萄牙语","意大利语","俄语","阿拉伯语"};
            add(translation,action(MainActivity.this,"选择常用语言",v->new AlertDialog.Builder(MainActivity.this)
                    .setTitle("目标语言").setItems(languages,(d,i)->{
                        target.setText(languages[i]); target.setError(null);
                    }).show()),4,false);
            LinearLayout prompt=box(false); add(form,prompt,0,false);
            custom=multiline(prompt,"自定义提示词（最多 "+Proofread.PROMPT_LIMIT+" 字）",saved.custom,4);
            add(prompt,action(MainActivity.this,"恢复默认提示词",v->choices.check(choices.findViewWithTag(Mode.CONCISE).getId())),6,false);
            choices.setOnCheckedChangeListener((group,id)->{
                Mode mode=selectedMode();
                translation.setVisibility(mode==Mode.TRANSLATE ? View.VISIBLE : View.GONE);
                prompt.setVisibility(mode==Mode.CUSTOM ? View.VISIBLE : View.GONE);
                switch (mode) {
                    case ORIGINAL: help.setText("仅基础纠错，不额外整理。"); break;
                    case CONCISE: help.setText(Proofread.DEFAULT_PROMPT); break;
                    case TRANSLATE: help.setText("按稳定短句翻译成目标语言。本地模型适合短句，过长或翻译失败时保留原文。"); break;
                    case CUSTOM: help.setText("可用多种语言填写。翻译请改选「翻译」模板。"); break;
                }
            });
            choices.check(checked);
        }

        private Mode selectedMode() {
            return (Mode)choices.findViewById(choices.getCheckedRadioButtonId()).getTag();
        }

        ModelCardSettings read(ModelCardSettings saved) {
            Mode mode=selectedMode();
            String language=target.getText().toString().trim();
            String instruction=custom.getText().toString();
            if (!Proofread.validTranslationTarget(language)) {
                if (mode==Mode.TRANSLATE) {
                    target.setError("请填 1–40 字的语言名，仅限字母、空格和短横线"); target.requestFocus(); return null;
                }
                language=saved.language;
            }
            if (!Proofread.validPrompt(instruction) || Proofread.blankPrompt(instruction)) {
                if (mode==Mode.CUSTOM) {
                    custom.setError("请填写 1–"+Proofread.PROMPT_LIMIT+" 字的提示词"); custom.requestFocus(); return null;
                }
                instruction=saved.custom;
            }
            return new ModelCardSettings(saved.description,mode,language,instruction);
        }
    }

    private boolean wasInstalling;
    private void updateTransfer() {
        progressUi.removeCallbacks(tick);
        for (Runnable binding : transferBindings) binding.run();
        if (ModelFiles.running!=null && ModelFiles.refresh!=null) progressUi.postDelayed(tick,350);
    }
    private void modelRefresh() {
        boolean busy=ModelFiles.running!=null;
        if (!busy && section==1 && wasInstalling) display();
        else { sync(); updateTransfer(); }
        wasInstalling=busy;
    }
    private void hint(String s) { Toast.makeText(this,s,Toast.LENGTH_LONG).show(); }
    private boolean editable() {
        if (live() || DictationService.starting) hint("请先关闭待命，再调整模型");
        else if (ModelFiles.running!=null) hint("请等待当前任务完成，或先取消");
        else return true;
        return false;
    }
    private void choose(Runnable activate) {
        if (!editable()) return;
        try {
            activate.run();
            DictationService.modelFailed=false;
            ModelFiles.progress="";
            display();
        } catch (IllegalStateException bad) { hint(bad.getMessage()); }
    }
    private void preferences(LinearLayout page) {
        text(page, "麦克风、悬浮窗、输入权限与应用更新。", 13, MUTED, false, 5);
        LinearLayout input = panel(page, false, false, 16);
        if (Build.VERSION.SDK_INT >= 33) {
            text(input, "无障碍直接输入（可选）", 18, TEXT, true, 0);
            TextView details=text(input, "", 14, MUTED, false, 10);
            TextView manage=action(this, "打开无障碍设置", v -> directSettings());
            add(input,manage,10,false);
            bindings.add(()->{
                boolean waiting=inputState==HomeState.Input.WAITING;
                boolean ready=inputState==HomeState.Input.CONNECTED;
                details.setText(ready ? "已连接，可继续使用当前键盘。"
                        : "无障碍未开启或未连接：将自动使用剪贴板模式，识别结束后复制到剪贴板，请长按输入框选择「粘贴」。");
                manage.setVisibility(ready ? View.GONE : View.VISIBLE);
                manage.setText(waiting ? "查看系统连接状态" : "打开无障碍设置");
            });
        } else {
            text(input, "语音输入法", 18, TEXT, true, 0);
            text(input, HomeState.KEYBOARD.help, 14, MUTED, false, 10);
            add(input, action(this, "管理输入法", v -> system(Settings.ACTION_INPUT_METHOD_SETTINGS)), 10, false);
            add(input, action(this, "选择输入法", v -> getSystemService(InputMethodManager.class).showInputMethodPicker()), 8, false);
        }
        LinearLayout background = panel(page, false, false, 14);
        text(background, "无障碍权限与后台运行", 18, TEXT, true, 0);
        text(background, "应用被系统关闭后，需要重新开启无障碍权限；建议允许语流后台运行，这样只需在手机重启之后重新开启一次。", 14, MUTED, false, 10);
        text(background, "无障碍未开启或未连接时，会自动使用剪贴板模式：识别结束后把文字复制到剪贴板，需要长按输入框粘贴。", 14, MUTED, false, 6);
        text(background, "开启无障碍后直接返回语流即可，无需重新打开应用。若仍显示未开启，请再点「打开无障碍设置」确认开关已开启并在系统弹窗中允许。", 14, MUTED, false, 6);
        text(background, "为了在后台保持运行，请完成下方「后台运行权限」中的系统设置。", 14, MUTED, false, 6);
        LinearLayout backgroundPermissions = panel(page, false, false, 14);
        text(backgroundPermissions, "后台运行权限", 18, TEXT, true, 0);
        text(backgroundPermissions, "点「去设置」打开系统页面，按提示允许语流在后台运行。", 14, MUTED, false, 10);
        if (SystemPages.hasVivoBackground(this)) {
            permissionLink(backgroundPermissions, "关联启动", v -> openVivoBackground("关联启动"));
            permissionLink(backgroundPermissions, "后台弹出界面", v -> openVivoBackground("后台弹出界面"));
            permissionLink(backgroundPermissions, "后台耗电", v -> openBackgroundPower());
        } else {
            if (SystemPages.hasAutostart(this)) permissionLink(backgroundPermissions, "自启动", v -> openAutostart());
            permissionLink(backgroundPermissions, "电池优化", v -> openBackgroundPower());
        }
        LinearLayout perm = panel(page, false, false, 14);
        text(perm, "听写权限", 18, TEXT, true, 0);
        permission(perm, "悬浮窗", () -> Settings.canDrawOverlays(this), v -> openOverlaySettings());
        permission(perm, "麦克风", () -> allowed(Manifest.permission.RECORD_AUDIO), v -> ask(Manifest.permission.RECORD_AUDIO, 31));
        if (Build.VERSION.SDK_INT >= 33) permission(perm, "通知（可选）",
                () -> allowed(Manifest.permission.POST_NOTIFICATIONS), v -> ask(Manifest.permission.POST_NOTIFICATIONS, 32));
        LinearLayout update = panel(page, false, false, 14);
        text(update, "软件更新", 18, TEXT, true, 0);
        text(update, "从 GitHub 检查 Android 正式版。确认后下载 APK，需手动安装。", 14, MUTED, false, 10);
        TextView check = action(this, "", v -> checkAndroidUpdate());
        add(update, check, 10, false);
        bindings.add(() -> {
            check.setEnabled(!checkingUpdate);
            check.setText(checkingUpdate ? "正在检查…" : "检查 Android 更新");
        });
    }

    private void checkAndroidUpdate() {
        if (checkingUpdate) return;
        checkingUpdate = true;
        sync();
        new Thread(() -> {
            AndroidUpdates.Result result = null;
            try {
                long installed = getPackageManager().getPackageInfo(getPackageName(), 0).getLongVersionCode();
                result = AndroidUpdates.check(installed);
            } catch (java.io.IOException | org.json.JSONException | PackageManager.NameNotFoundException ignored) {
                // Do not log URL details or raw responses. Report a generic failure in the UI.
            }
            AndroidUpdates.Result checked = result;
            runOnUiThread(() -> showAndroidUpdate(checked));
        }, "android-update-check").start();
    }

    private void showAndroidUpdate(AndroidUpdates.Result result) {
        checkingUpdate = false;
        if (isDestroyed() || isFinishing()) return;
        sync();
        if (result == null) { hint("无法检查 Android 更新，请稍后重试。"); return; }
        if (result.state == AndroidUpdates.State.NO_CATALOG) { hint("当前发布未提供 Android 更新信息。"); return; }
        if (result.state == AndroidUpdates.State.UP_TO_DATE) { hint("当前 Android 版本无需更新。"); return; }
        boolean apk=result.downloadUrl.endsWith(".apk");
        new AlertDialog.Builder(this).setTitle("发现 Android 新版 " + result.version)
                .setMessage(apk ? "从 GitHub 下载正式签名 APK，下载完成后打开文件覆盖安装。"
                        : "此版本提供 ZIP，请前往 GitHub 发布页下载，解压后安装 APK。")
                .setPositiveButton(apk ? "下载更新" : "打开发布页", (dialog, which) -> {
                    Intent browser = new Intent(Intent.ACTION_VIEW, Uri.parse(result.downloadUrl));
                    browser.addCategory(Intent.CATEGORY_BROWSABLE);
                    try { startActivity(browser); }
                    catch (ActivityNotFoundException unavailable) { hint("没有可用的浏览器。"); }
                }).setNegativeButton("取消", null).show();
    }

    private void permission(LinearLayout parent, String name, java.util.function.BooleanSupplier enabled, View.OnClickListener open) {
        LinearLayout row = box(true); add(parent, row, 10, false);
        add(row, label(this, name, 15, TEXT, false), 0, true);
        TextView button = action(this, "", open); add(row, button, 6, false);
        bindings.add(() -> button.setText(enabled.getAsBoolean() ? "已允许" : "去开启"));
    }
    private void permissionLink(LinearLayout parent, String name, View.OnClickListener open) {
        LinearLayout row = box(true); add(parent, row, 10, false);
        add(row, label(this, name, 15, TEXT, false), 0, true);
        add(row, action(this, "去设置", open), 6, false);
    }

    private HomeState.Input inputState;
    private HomeState.Input inputStatus() {
        if (Build.VERSION.SDK_INT >= 33) return DirectInput.status(this);
        String id = Settings.Secure.getString(getContentResolver(), Settings.Secure.DEFAULT_INPUT_METHOD);
        return new ComponentName(this,VoiceKeyboard.class).equals(id==null ? null : ComponentName.unflattenFromString(id))
                ? HomeState.Input.CONNECTED : HomeState.Input.LEGACY;
    }

    private void setup() { section = 2; display(); }
    private boolean openSystemPage(Intent intent) {
        try { startActivity(intent); return true; }
        catch (ActivityNotFoundException | SecurityException unavailable) { return false; }
    }
    private void directSettings() {
        if (!SystemPages.accessibility(this, new ComponentName(this, DirectInput.class), this::openSystemPage, this::hint)) {
            hint(SystemPages.ACCESSIBILITY_MANUAL);
        }
    }
    private void system(String action) {
        if (!openSystemPage(new Intent(action))) hint("请在系统设置中手动打开");
    }

    private static boolean live(){return DictationService.active!=null;}
    private boolean allowed(String p){return checkSelfPermission(p)==PackageManager.PERMISSION_GRANTED;}
    private boolean loaded() { return live() && DictationService.active.isLoaded(); }
    private void openSettings(String action){
        if (!openSystemPage(new Intent(action,Uri.fromParts("package",getPackageName(),null))))
            hint("请在系统设置的应用权限中开启");
    }
    private void openOverlaySettings(){
        if (!SystemPages.overlay(this, this::openSystemPage, this::hint)) {
            hint(SystemPages.OVERLAY_MANUAL);
        }
    }
    private void openVivoBackground(String name){
        if (!SystemPages.openVivoBackground(this, name, this::openSystemPage, this::hint)) {
            hint(SystemPages.BACKGROUND_MANUAL);
        }
    }
    private void openAutostart(){
        if (!SystemPages.openAutostart(this, this::openSystemPage, this::hint)) {
            hint(SystemPages.AUTOSTART_MANUAL);
        }
    }
    private void openBackgroundPower(){
        if (!SystemPages.openBackgroundPower(this, this::openSystemPage, this::hint)) {
            hint(SystemPages.BATTERY_MANUAL);
        }
    }
    private void ask(String perm,int id){
        if (allowed(perm) || (getPreferences(0).getBoolean(perm,false)&&!shouldShowRequestPermissionRationale(perm)))
            openSettings(Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
        else {getPreferences(0).edit().putBoolean(perm,true).apply();requestPermissions(new String[]{perm},id);}
    }
    private void toggle(){
        if (live()) {stopService(new Intent(this,DictationService.class));return;}
        if (DictationService.starting) { hint("正在启动悬浮听写，请稍候"); return; }
        if (ModelFiles.running!=null) { hint("请等待模型安装完成"); return; }
        if (!library.ready(ModelLibrary.ASR,library.selected(ModelLibrary.ASR))) {
            section=1; display(); hint("识别模型未准备好，请切换内置模型后重试"); return;
        }
        if (Build.VERSION.SDK_INT < 33 && inputStatus()!=HomeState.Input.CONNECTED) { setup(); return; }
        if (!Settings.canDrawOverlays(this)) {openOverlaySettings();return;}
        if (!allowed(Manifest.permission.RECORD_AUDIO)) {ask(Manifest.permission.RECORD_AUDIO,31);return;}
        try {
            DictationService.starting=true; sync();
            startForegroundService(new Intent(this,DictationService.class));
        } catch (RuntimeException e) {
            DictationService.starting=false; hint("请在前台重试并检查系统权限"); sync();
        }
    }

    private void sync() {
        inputState=inputStatus();
        if (live() && !DictationService.canRecord(this)) stopService(new Intent(this, DictationService.class));
        syncRecents();
        for (Runnable binding : bindings) binding.run();
    }
    /**
     * While dictation is active, hide this task from Recents. Swiping a card is a
     * force-stop on vivo and several other ROMs, which also removes the accessibility
     * grant; an excluded task is not killed this way. The card is still visible while
     * the activity itself is on top, and returns when dictation stops.
     */
    private void syncRecents() {
        try {
            ActivityManager manager = getSystemService(ActivityManager.class);
            if (manager == null) return;
            boolean hide = live() || DictationService.starting;
            for (ActivityManager.AppTask task : manager.getAppTasks()) task.setExcludeFromRecents(hide);
        } catch (RuntimeException ignored) {
            // Best-effort: older ROMs may reject the task operation; the foreground
            // service and the background permission screens are still unaffected.
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] grants) {
        super.onRequestPermissionsResult(code, p, grants); sync();
    }
    @Override protected void onStart() { super.onStart(); wasInstalling=true; ModelFiles.refresh=this::modelRefresh; DictationService.refresh = this::sync; modelRefresh(); }
    @Override protected void onResume() {
        super.onResume();
        if (live()) DictationService.active.restoreStandby();
        sync();
    }
    @Override protected void onStop() {
        progressUi.removeCallbacks(tick); ModelFiles.refresh=null; DictationService.refresh=null; super.onStop();
    }
}
