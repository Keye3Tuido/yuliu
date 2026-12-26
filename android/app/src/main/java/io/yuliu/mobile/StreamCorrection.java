package io.yuliu.mobile;

import java.util.ArrayList;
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
    private final StringBuilder output=new StringBuilder();
    private String raw="", sample="";
    private long sampledAt, changedAt;
    private int stable, consumed;
    private Future<String> pending;
    private int end;
    boolean fallback;

    private static final class Part {
        final int end, length;
        final boolean fallback;
        Part(int end,int length,boolean fallback) {
            this.end=end; this.length=length; this.fallback=fallback;
        }
    }

    StreamCorrection(ExecutorService worker,Processor processor,boolean translating) {
        this.worker=worker; this.processor=processor; this.translating=translating;
    }

    // A later ASR snapshot may rewrite a suffix. Keep only exact source-prefix matches,
    // including a still-running request when stop merely appends the last words.
    private void update(String text,long now) {
        if (text.equals(raw)) return;
        int same=0;
        while (same<text.length() && same<raw.length() && text.charAt(same)==raw.charAt(same)) same++;
        if (pending!=null && same<end) cancel();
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
        if (pending==null) schedule(pause ? raw.length() : stable,pause);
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

    private int split(int limit,boolean flush) {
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
        if (flush && max==raw.length()) return max;
        if (phrase>consumed) return phrase;
        if (safe-consumed>=MIN) return safe;
        // An exceptionally long token still cannot exceed the model input budget.
        return limit-consumed>=LIMIT ? max : consumed;
    }

    private void schedule(int limit,boolean flush) {
        end=split(limit,flush);
        if (end==consumed) return;
        String source=raw.substring(consumed,end).trim();
        if (source.codePoints().noneMatch(Character::isLetterOrDigit)) {
            // The decoder can add punctuation after the model already closed the phrase.
            if (source.length()==1 && consumed>0 && output.length()>0
                    && Character.isLetterOrDigit(raw.codePointBefore(consumed))) {
                int group="。.！!？?，,；;".indexOf(source.charAt(0));
                int last="。.！!？?，,；;".indexOf(output.charAt(output.length()-1));
                if (group>=0 && last>=0 && group/2==last/2) source="";
            }
            append(source,false);
            return;
        }
        String request=source;
        pending=worker.submit(()->processor.apply(request));
    }

    private void append(String value,boolean rejected) {
        String fragment=raw.substring(consumed,end);
        int left=0, right=fragment.length();
        while (left<right && fragment.charAt(left)<=32) left++;
        while (right>left && fragment.charAt(right-1)<=32) right--;
        if (rejected) value=fragment.trim();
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
        append(value,value==null || value.isEmpty());
    }

    String finish(String text,BooleanSupplier cancelled,Consumer<String> preview) {
        update(text,0);
        long until=System.nanoTime()+TimeUnit.SECONDS.toNanos(30);
        while (consumed<raw.length()) {
            if (cancelled.getAsBoolean()) { cancel(); return ""; }
            if (System.nanoTime()>=until) {
                cancel(); fallback=true; return output+raw.substring(consumed);
            }
            if (pending==null) schedule(raw.length(),true);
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
            // Bound a stalled inference, not a backlog that is making progress.
            until=System.nanoTime()+TimeUnit.SECONDS.toNanos(30);
            if (consumed<raw.length()) preview.accept(display());
        }
        return output.toString();
    }

    boolean busy() { return pending!=null && !pending.isDone(); }

    void cancel() {
        if (pending!=null) pending.cancel(true);
        pending=null;
    }
}
