package io.yuliu.mobile;

import java.util.function.BiConsumer;
import java.util.function.BiFunction;

/** Card-local preferences, independent of downloaded files, service credentials and selection. */
final class ModelCardSettings {
    static final int DESCRIPTION_LIMIT = 500;
    static final String DEFAULT_LANGUAGE = "中文";
    enum Mode {
        ORIGINAL("原样输出"), CONCISE("精简口语"), TRANSLATE("翻译"), CUSTOM("自定义");
        final String label;
        Mode(String label) { this.label=label; }
    }

    final String description, language, custom;
    final Mode mode;

    ModelCardSettings(String description, Mode mode, String language, String custom) {
        this.description=validDescription(description) ? description : "";
        this.custom=Proofread.validPrompt(custom) ? custom : "";
        boolean valid=Proofread.validTranslationTarget(language);
        this.language=valid ? language : DEFAULT_LANGUAGE;
        if ((mode==Mode.TRANSLATE && !valid) || (mode==Mode.CUSTOM && Proofread.blankPrompt(this.custom)))
            this.mode=Mode.ORIGINAL;
        else this.mode=mode;
    }

    static boolean validDescription(String text) {
        return text.indexOf(0)<0 && text.codePointCount(0,text.length())<=DESCRIPTION_LIMIT;
    }

    static ModelCardSettings legacy(boolean enabled, String prompt) {
        boolean custom=Proofread.validPrompt(prompt) && !Proofread.blankPrompt(prompt) && !Proofread.DEFAULT_PROMPT.equals(prompt);
        Mode mode=!enabled ? Mode.ORIGINAL : custom ? Mode.CUSTOM : Mode.CONCISE;
        return new ModelCardSettings("",mode,DEFAULT_LANGUAGE,custom ? prompt : "");
    }

    static String prefix(String kind, String id) {
        // The two built-in cards share the same ID.
        return "settings."+kind+"."+id+".";
    }

    static ModelCardSettings read(String key, BiFunction<String,String,String> get) {
        Mode mode;
        try { mode=Mode.valueOf(get.apply(key+"mode",Mode.ORIGINAL.name())); }
        catch (IllegalArgumentException invalid) { mode=Mode.ORIGINAL; }
        return new ModelCardSettings(get.apply(key+"description",""),mode,
                get.apply(key+"language",""),get.apply(key+"custom",""));
    }

    void write(String key, BiConsumer<String,String> put) {
        put.accept(key+"description",description);
        put.accept(key+"mode",mode.name());
        put.accept(key+"language",language);
        put.accept(key+"custom",custom);
    }

    String cleanup() {
        return mode==Mode.CONCISE ? Proofread.DEFAULT_PROMPT : mode==Mode.CUSTOM ? custom : "";
    }

    String translation() { return mode==Mode.TRANSLATE ? language : ""; }
}
