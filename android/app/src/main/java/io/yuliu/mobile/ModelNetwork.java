package io.yuliu.mobile;

import java.net.*;
import java.io.*;

/** Redirects are only for public weights. Never forward requests containing user data or credentials. */
final class ModelNetwork {
    static URL validate(String s) throws IOException {
        URL url = new URL(s);
        String host = url.getHost();
        boolean loopback = host.equals("127.0.0.1") || host.equals("localhost") || host.equals("[::1]");
        if (host.isEmpty() || url.getUserInfo()!=null || url.getRef()!=null || s.contains("\\") || s.indexOf('\n')>=0
                || !("https".equals(url.getProtocol()) || (loopback && "http".equals(url.getProtocol()))))
            throw new IOException("请使用 HTTPS 地址，或本机 127.0.0.1");
        return url;
    }
    static HttpURLConnection open(URL u, boolean api) throws IOException {
        HttpURLConnection c=(HttpURLConnection) validate(u.toString()).openConnection();
        c.setInstanceFollowRedirects(false); c.setUseCaches(false);
        c.setConnectTimeout(api ? 5000 : 15000); c.setReadTimeout(api ? 14000 : 35000);
        c.setRequestProperty("Accept-Encoding", "identity");
        return c;
    }
    static HttpURLConnection download(String url) throws IOException {
        return download(url,null,null);
    }
    interface Started { void track(HttpURLConnection connection) throws IOException; }
    static HttpURLConnection download(String url, String range, Started started) throws IOException {
        URL u=validate(url);
        for (int n=0; n<=7; ++n) {
            HttpURLConnection c=open(u,false);
            try {
                if (started!=null) started.track(c);
                if (range!=null) c.setRequestProperty("Range",range);
                int code=c.getResponseCode();
                if (code==200 || range!=null && (code==206 || code==416 || code==400 || code==405 || code==501)) return c;
                String next=c.getHeaderField("Location");
                if (code<300 || code>=400 || next==null) throw new IOException("下载失败 · HTTP "+code);
                URL to = new URL(u,next);
                if ("https".equals(u.getProtocol()) && !"https".equals(to.getProtocol())) throw new IOException("拒绝非安全跳转");
                u=to;
            } catch (IOException e) { c.disconnect(); throw e; }
            c.disconnect();
        }
        throw new IOException("下载跳转过多");
    }
}
