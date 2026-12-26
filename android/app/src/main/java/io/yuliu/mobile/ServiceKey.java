package io.yuliu.mobile;

import android.security.keystore.*;
import android.util.Base64;
import java.security.KeyStore;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

/** Each credential is sealed with a private device key and bound to its endpoint. */
final class ServiceKey {
    private static final String ALIAS="model-service-key";
    private static synchronized SecretKey key() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore"); ks.load(null);
        if (ks.containsAlias(ALIAS)) return (SecretKey)ks.getKey(ALIAS,null);
        KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    static String seal(String url,String secret) throws Exception {
        if (secret.isEmpty()) return "";
        if (secret.contains("\n") || secret.contains("\r")) throw new IllegalArgumentException("密钥中不能换行");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE,key());
        cipher.updateAAD(url.getBytes("UTF-8"));
        return Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(cipher.doFinal(secret.getBytes("UTF-8")),Base64.NO_WRAP);
    }
    static String unseal(String url,String encrypted) throws Exception {
        if (encrypted.isEmpty()) return "";
        String[] halves=encrypted.split(":");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(halves[0],0)));
        cipher.updateAAD(url.getBytes("UTF-8"));
        return new String(cipher.doFinal(Base64.decode(halves[1],0)),"UTF-8");
    }
}
