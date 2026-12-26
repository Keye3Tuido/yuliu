package io.yuliu.mobile;

import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** A service is never picked as a fallback. Only the explicit selection reaches this adapter. */
final class RemoteInference {
    private final String endpoint, model, auth;
    volatile HttpURLConnection current;
    RemoteInference(JSONObject spec) throws Exception {
        endpoint=spec.getString("endpoint"); model=spec.getString("model");
        auth=ServiceKey.unseal(endpoint,spec.optString("credential"));
    }
    private JSONObject post(String route, String type, byte[] data) throws Exception {
        HttpURLConnection c=ModelNetwork.open(new URL(endpoint+route),true); current=c;
        try {
            c.setRequestMethod("POST"); c.setDoOutput(true); c.setFixedLengthStreamingMode(data.length);
            c.setRequestProperty("Content-Type",type);
            if (!auth.isEmpty()) c.setRequestProperty("Authorization","Bearer "+auth);
            try (OutputStream out=c.getOutputStream()) {out.write(data);}
            int status=c.getResponseCode();
            if (status!=200) throw new IOException("服务未能处理请求 · HTTP "+status);
            try (InputStream in=c.getInputStream(); ByteArrayOutputStream b=new ByteArrayOutputStream()) {
                byte[] buf=new byte[4096];
                for (int n; (n=in.read(buf))!=-1;) { if (b.size()+n>65536) throw new IOException("响应过长"); b.write(buf,0,n); }
                return new JSONObject(b.toString("UTF-8"));
            }
        } finally { current=null; c.disconnect(); }
    }
    private static void little(ByteArrayOutputStream out,int v,int n){ for (int i=0;i<n;i++) out.write(v>>>(i*8)); }
    private static void append(ByteArrayOutputStream out,String text) throws IOException { out.write(text.getBytes(StandardCharsets.UTF_8)); }
    String recognize(byte[] pcm) throws Exception {
        String boundary="dictation-"+UUID.randomUUID();
        ByteArrayOutputStream data=new ByteArrayOutputStream(pcm.length+1024);
        append(data,"--"+boundary+"\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n"+model+"\r\n");
        append(data,"--"+boundary+"\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.wav\"\r\nContent-Type: audio/wav\r\n\r\n");
        append(data,"RIFF"); little(data,pcm.length+36,4);append(data,"WAVEfmt "); little(data,16,4);
        little(data,1,2);little(data,1,2);little(data,16000,4);little(data,32000,4);little(data,2,2);little(data,16,2);
        append(data,"data");little(data,pcm.length,4);data.write(pcm);append(data,"\r\n--"+boundary+"--\r\n");
        return post("/audio/transcriptions","multipart/form-data; boundary="+boundary,data.toByteArray()).getString("text").trim();
    }
    String correct(String text,String prompt,String target) throws Exception {
        boolean translating=!target.isEmpty();
        if (translating && text.length()>400) return "";
        JSONArray messages=new JSONArray().put(new JSONObject().put("role","system").put("content",Proofread.systemGuide(prompt,target)))
                .put(new JSONObject().put("role","user").put("content",text));
        JSONObject request=new JSONObject().put("model",model).put("messages",messages).put("temperature",0)
                .put("max_tokens",Proofread.tokenBudget(text.length(),translating)).put("stream",false);
        JSONObject choice=post("/chat/completions","application/json",request.toString().getBytes(StandardCharsets.UTF_8))
                .getJSONArray("choices").getJSONObject(0);
        if (translating && !choice.isNull("finish_reason") && !"stop".equals(choice.optString("finish_reason"))) return "";
        Object content=choice.getJSONObject("message").opt("content");
        return content instanceof String ? (String)content : "";
    }
}
