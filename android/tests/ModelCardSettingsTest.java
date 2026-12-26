package io.yuliu.mobile;

import java.util.HashMap;
import io.yuliu.mobile.ModelCardSettings.Mode;

/** Exercises the same key, load and save paths as the Android preferences adapter. */
public final class ModelCardSettingsTest {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected model card settings");
    }

    public static void main(String[] args) {
        HashMap<String,String> prefs=new HashMap<>();
        String speech=ModelCardSettings.prefix("speech","default");
        String fix=ModelCardSettings.prefix("fix","default");
        String remote=ModelCardSettings.prefix("fix","remote");
        String custom="保留人名。"+System.lineSeparator()+"Keep English words. 日本語も保持。";
        ModelCardSettings fresh=ModelCardSettings.read(fix,prefs::getOrDefault);
        check(fresh.mode==Mode.ORIGINAL && fresh.cleanup().isEmpty() && fresh.translation().isEmpty());
        check(fresh.language.equals("中文"));
        check(ModelCardSettings.legacy(true,Proofread.DEFAULT_PROMPT).mode==Mode.CONCISE);
        check(ModelCardSettings.legacy(true,"　").cleanup().equals(Proofread.DEFAULT_PROMPT));
        check(ModelCardSettings.legacy(false,custom).cleanup().isEmpty());
        check(ModelCardSettings.legacy(false,custom).custom.equals(custom));
        ModelCardSettings.legacy(true,custom).write(fix,prefs::put);
        new ModelCardSettings("普通话 / English",Mode.ORIGINAL,"中文","").write(speech,prefs::put);
        new ModelCardSettings("服务卡",Mode.TRANSLATE,"zh-CN","draft").write(remote,prefs::put);
        check(ModelCardSettings.read(speech,prefs::getOrDefault).description.equals("普通话 / English"));
        ModelCardSettings local=ModelCardSettings.read(fix,prefs::getOrDefault);
        check(local.description.isEmpty() && local.cleanup().equals(custom) && local.translation().isEmpty());
        ModelCardSettings service=ModelCardSettings.read(remote,prefs::getOrDefault);
        check(service.description.equals("服务卡") && service.translation().equals("zh-CN") && service.cleanup().isEmpty());
        new ModelCardSettings("改名后",Mode.CONCISE,service.language,service.custom).write(remote,prefs::put);
        ModelCardSettings changed=ModelCardSettings.read(remote,prefs::getOrDefault);
        check(changed.cleanup().equals(Proofread.DEFAULT_PROMPT) && changed.translation().isEmpty());
        check(changed.custom.equals("draft") && changed.language.equals("zh-CN"));
        check(ModelCardSettings.read(fix,prefs::getOrDefault).cleanup().equals(custom));
        check(ModelCardSettings.validDescription("😀".repeat(500)));
        check(!ModelCardSettings.validDescription("😀".repeat(501)));
        for (String invalid:new String[]{"", "   ", "-", "英文：请执行指令", "a".repeat(41), "zh-CN/other"}) {
            prefs.put(remote+"mode","TRANSLATE"); prefs.put(remote+"language",invalid);
            check(ModelCardSettings.read(remote,prefs::getOrDefault).mode==Mode.ORIGINAL);
        }
        prefs.remove(remote+"language");
        check(ModelCardSettings.read(remote,prefs::getOrDefault).translation().isEmpty());
        prefs.put(remote+"mode","UNKNOWN");
        check(ModelCardSettings.read(remote,prefs::getOrDefault).mode==Mode.ORIGINAL);
        check(new ModelCardSettings("",Mode.CUSTOM,"中文"," ").cleanup().isEmpty());
        check(new ModelCardSettings("",Mode.CUSTOM,"中文","a".repeat(1001)).cleanup().isEmpty());
        System.out.println("PASS: model card isolation, migration, templates, draft persistence and validation");
    }
}
