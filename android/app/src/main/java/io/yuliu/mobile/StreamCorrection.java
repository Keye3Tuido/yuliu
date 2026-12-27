package io.yuliu.mobile;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;

/** ASR-thread state. Only immutable, bounded fragments leave for the single model worker. */
final class StreamCorrection {
    interface Processor { String apply(String source) throws Exception; }
    private static final int HOLD_MS=180, PAUSE_MS=350, MIN=10, LIMIT=64;
    private final ExecutorService worker;
    private final Processor processor;
    private final boolean translating;
    private final ArrayList<Part> parts=new ArrayList<>();
    // Engines fixes model, prompt and language per stream; no preceding text enters
    // a request. If that changes, key on the full context instead of just the fragment.
    private static final int CACHE_LIMIT=256;
    private final LinkedHashMap<String,String> completed=new LinkedHashMap<>();
    private final StringBuilder output=new StringBuilder();
    private String raw="", sample="";
    private long sampledAt, changedAt;
    private int stable, consumed;
    private Future<String> pending;
    private int end;
    boolean fallback;

    private static final class Part {
        final int end;
        int length;
        final boolean fallback;
        Part(int end,int length,boolean fallback) {
            this.end=end; this.length=length; this.fallback=fallback;
        }
    }

    StreamCorrection(ExecutorService worker,Processor processor,boolean translating) {
        this.worker=worker; this.processor=processor; this.translating=translating;
    }

    private static boolean content(int cp) {
        int type=Character.getType(cp);
        return Character.isLetterOrDigit(cp) || type==Character.OTHER_SYMBOL
                || type==Character.CURRENCY_SYMBOL || type==Character.MATH_SYMBOL || cp=='%';
    }

    // Map a processed prefix to the revised hypothesis when only punctuation
    // or whitespace changed. Never skip new words or a changed character.
    private static int boundary(String oldRaw,int oldEnd,String next) {
        int oi=0, ni=0, oldTail=0, newTail=0;
        while (oi<oldEnd) {
            int cp=oldRaw.codePointAt(oi);
            int width=Character.charCount(cp);
            if (content(cp)) {
                while (ni<next.length() && !content(next.codePointAt(ni)))
                    ni+=Character.charCount(next.codePointAt(ni));
                if (ni>=next.length() || next.codePointAt(ni)!=cp) return -1;
                ni+=width;
                oldTail=oi+width; newTail=ni;
            }
            oi+=width;
        }
        // Keep only trailing punctuation that the old result already included.
        // New punctuation stays in the tail and is handled without a model call.
        while (oldTail<oldEnd && newTail<next.length()
                && oldRaw.charAt(oldTail)==next.charAt(newTail)) {
            oldTail++; newTail++;
        }
        return newTail;
    }

    // A later ASR snapshot may rewrite a suffix. Exact text matches keep parts
    // intact; a punctuation-only final hypothesis reuses them instead of
    // recomputing every already processed fragment.
    private void update(String text,long now) {
        if (text.equals(raw)) return;
        int same=0;
        while (same<text.length() && same<raw.length() && text.charAt(same)==raw.charAt(same)) same++;
        int mapped=-1;
        if (consumed>0 && same<consumed) {
            mapped=boundary(raw,consumed,text);
            if (mapped>=0) {
                int newEnd=-1;
                boolean keep=false;
                if (pending!=null) {
                    newEnd=boundary(raw,end,text);
                    keep=newEnd>=mapped;
                    if (!keep) cancel();
                }
                for (int i=0;i<parts.size();i++) {
                    Part part=parts.get(i);
                    int target=boundary(raw,part.end,text);
                    if (target<0) throw new IllegalStateException("processed prefix changed");
                    parts.set(i,new Part(target,part.length,part.fallback));
                }
                consumed=mapped;
                raw=text;
                changedAt=now;
                sample=text; sampledAt=now;
                if (keep) { end=newEnd; stable=end; return; }
                stable=consumed;
                return;
            }
        }
        if (pending!=null && same<end) {
            // Only punctuation changed inside the outstanding fragment: its
            // content is still valid, so preserve the work already in flight.
            int mappedEnd=boundary(raw,end,text);
            if (mappedEnd>=consumed) {
                raw=text; end=mappedEnd; stable=end; sample=text; sampledAt=now; changedAt=now;
                return;
            }
            cancel();
        }
        while (consumed>same) {
            parts.remove(parts.size()-1);
            Part last=parts.isEmpty() ? null : parts.get(parts.size()-1);
            consumed=last==null ? 0 : last.end;
            output.setLength(last==null ? 0 : last.length);
            fallback=last!=null && last.fallback;
        }
        stable=Math.min(stable,same);
        if (sample.isEmpty()) { sampledAt=now; sample=text; }
        else if (same<sample.length()) sample=sample.substring(0,same);
        changedAt=now; raw=text;
    }

    String preview(String text,long now) {
        update(text,now);
        if (now-sampledAt>=HOLD_MS) {
            stable=sample.length(); sample=raw; sampledAt=now;
        }
        if (pending!=null && pending.isDone()) collect();
        boolean pause=now-changedAt>=PAUSE_MS;
        if (pending==null) schedule(pause ? raw.length() : stable,pause,false);
        return display();
    }

    private String display() {
        return translating ? output.toString() : output+raw.substring(consumed);
    }

    private static boolean word(int cp) {
        return Character.isDigit(cp) || Character.UnicodeScript.of(cp)==Character.UnicodeScript.LATIN;
    }

    private boolean boundary(int i) {
        if (i==0 || i==raw.length()) return true;
        if (Character.isLowSurrogate(raw.charAt(i))) return false;
        int before=raw.codePointBefore(i), after=raw.codePointAt(i);
        if (word(before) && word(after)) return false;
        return !(Character.isDigit(before) && ".,:/-".indexOf(after)>=0
                || Character.isDigit(after) && ".,:/-".indexOf(before)>=0);
    }

    private int split(int limit,boolean flush,boolean ending) {
        int max=Math.min(limit,consumed+LIMIT);
        if (max<=consumed) return consumed;
        if (max<raw.length() && Character.isLowSurrogate(raw.charAt(max))) max--;
        int safe=consumed, phrase=consumed;
        for (int i=consumed+1;i<=max;i++) {
            if (!boundary(i)) continue;
            safe=i;
            int ch=raw.charAt(i-1);
            if ("。！？!?；;".indexOf(ch)>=0 || ch=='.' && (i==raw.length() || Character.isWhitespace(raw.charAt(i)))) return i;
            if ("，、,".indexOf(ch)>=0) phrase=i;
        }
        // A live pause flush may wait for a full MIN-length fragment unless it
        // is translating or the utterance is ending; tiny fragments give the
        // local proofreader no context and usually come back unchanged.
        if (flush && max==raw.length() && (ending || translating || max-consumed>=MIN)) return max;
        if (phrase>consumed) return phrase;
        if (safe-consumed>=MIN) return safe;
        // An exceptionally long token still cannot exceed the model input budget.
        return limit-consumed>=LIMIT ? max : consumed;
    }

    private void schedule(int limit,boolean flush,boolean ending) {
        end=split(limit,flush,ending);
        if (end==consumed) return;
        String source=raw.substring(consumed,end).trim();
        if (source.codePoints().noneMatch(Character::isLetterOrDigit)) {
            append(source,false);
            return;
        }
        String cached=completed.get(source);
        if (cached!=null) { append(cached,false); return; }
        String request=source;
        pending=worker.submit(()->processor.apply(request));
    }

    private static String tidyValue(String value) {
        StringBuilder b=new StringBuilder(value.length());
        for (int i=0;i<value.length();i++) {
            char c=value.charAt(i);
            if ("，。！？；：、".indexOf(c)>=0 && b.length()>0 && b.charAt(b.length()-1)==c) continue;
            b.append(c);
        }
        return b.toString();
    }

    private static boolean weakPunctuation(char c) { return "，,、；;：:".indexOf(c)>=0; }
    private static boolean endPunctuation(char c) { return "。！？.!?".indexOf(c)>=0; }

    private void append(String value,boolean rejected) {
        String fragment=raw.substring(consumed,end);
        int left=0, right=fragment.length();
        while (left<right && fragment.charAt(left)<=32) left++;
        while (right>left && fragment.charAt(right-1)<=32) right--;
        if (rejected) value=fragment.trim();
        value=tidyValue(value);
        if (!value.isEmpty() && output.length()>0) {
            char last=output.charAt(output.length()-1);
            int k=0;
            while (k<value.length() && Character.isWhitespace(value.charAt(k))) k++;
            if (k<value.length()) {
                char first=value.charAt(k);
                if ((endPunctuation(last) && (weakPunctuation(first) || endPunctuation(first)))
                        || (weakPunctuation(last) && weakPunctuation(first))) {
                    // Do not append a second comma/full stop from the next fragment.
                    value=value.substring(0,k)+value.substring(k+1);
                } else if (weakPunctuation(last) && endPunctuation(first)) {
                    // A final stop replaces a trailing comma at the same boundary.
                    output.deleteCharAt(output.length()-1);
                    if (!parts.isEmpty()) parts.get(parts.size()-1).length=output.length();
                }
            }
        }
        if (translating && left==0 && output.length()>0 && !value.isEmpty()) {
            int prev=output.codePointBefore(output.length());
            if ((word(prev) || ".!?,;:".indexOf(prev)>=0) && word(value.codePointAt(0))) output.append(' ');
        }
        output.append(fragment,0,left).append(value).append(fragment,right,fragment.length());
        consumed=end; fallback|=rejected;
        parts.add(new Part(end,output.length(),fallback));
    }
    private void collect() {
        String value=null;
        try { value=pending.get(); }
        catch (ExecutionException | CancellationException failed) { /* keep this fragment */ }
        catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); }
        pending=null;
        boolean failed=value==null || value.isEmpty();
        if (!failed) {
            completed.put(raw.substring(consumed,end).trim(),value);
            if (completed.size()>CACHE_LIMIT) completed.remove(completed.keySet().iterator().next());
        }
        append(value,failed);
    }

    String finish(String text,BooleanSupplier cancelled,Consumer<String> preview) {
        return finish(text,cancelled,preview,0);
    }

    String finish(String text,BooleanSupplier cancelled,Consumer<String> preview,long budgetMs) {
        update(text,0);
        long until=System.nanoTime()+TimeUnit.MILLISECONDS.toNanos(budgetMs>0 ? budgetMs : 30000);
        while (consumed<raw.length()) {
            if (cancelled.getAsBoolean()) { cancel(); return ""; }
            if (System.nanoTime()>=until) {
                cancel(); fallback=true; return output+raw.substring(consumed);
            }
            if (pending==null) schedule(raw.length(),true,true);
            if (pending!=null) {
                try { pending.get(40,TimeUnit.MILLISECONDS); }
                catch (TimeoutException wait) { continue; }
                catch (ExecutionException | CancellationException failed) { /* collected below */ }
                catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt(); cancel(); return "";
                }
                collect();
            }
            if (cancelled.getAsBoolean()) return "";
            // Only translation and custom cleanup require all remaining requests.
            if (budgetMs==0) {
                until=System.nanoTime()+TimeUnit.SECONDS.toNanos(30);
                if (consumed<raw.length()) preview.accept(display());
            }
        }
        return output.toString();
    }

    boolean busy() { return pending!=null && !pending.isDone(); }

    void cancel() {
        if (pending!=null) pending.cancel(true);
        pending=null;
    }
}
