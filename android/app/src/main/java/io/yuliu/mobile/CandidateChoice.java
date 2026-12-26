package io.yuliu.mobile;

import java.util.function.BiFunction;

/** Keep lexical disagreements away from the text-only judge: it cannot replay the audio. */
final class CandidateChoice {
    private static String words(String s) { return s.replaceAll("[，。！？；、,!?;.]", "").trim(); }
    private static boolean multilingual(String s) {
        return s.matches(".*[ぁ-ヿ가-힣].*") || s.matches(".*[佢哋喺唔咗嘅啲嚟冇嘢咩嗰嘞].*");
    }

    static String choose(String live,String second,BiFunction<String,String,String> judge) {
        if (live.isEmpty()) return second;
        if (second.isEmpty() || live.equals(second)) return live;
        // The bilingual transducer often romanizes Japanese, or guesses Mandarin for Cantonese.
        if (multilingual(second) && !multilingual(live)
                && !live.matches(".*[0-9不没無无未别否].*") && !live.matches("(?i).*\\b(?:no|not|never|don't)\\b.*")
                && !second.matches(".*[0-9].*")) return second;
        if (!words(live).equals(words(second)) || live.matches(".*[0-9].*")) return live;
        if (judge==null || live.length()+second.length()>300) return live;
        // Only accept an alternate when reversing the order does not change the choice.
        try {
            return "B".equals(judge.apply(live,second)) && "A".equals(judge.apply(second,live)) ? second : live;
        } catch (RuntimeException | LinkageError ignored) { return live; }
    }
}
