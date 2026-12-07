package com.weviewcam.client.core.discovery;

import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import javax.crypto.Cipher;
import javax.crypto.spec.SecretKeySpec;

/**
 * Pure-Java cryptographic and IP-allocation helpers for Hikvision SADP
 * cross-subnet encrypted activation (exchangecode RSA-1024 + AES-128-ECB),
 * SADP IP update (Base64(MD5)), and batch sequential IPv4 assignment.
 */
public final class SadpCryptoHelper {

    private static final char[] B64_CHARS =
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/".toCharArray();

    private SadpCryptoHelper() {
    }

    public static KeyPair generateRsa1024KeyPair() throws Exception {
        KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
        kpg.initialize(1024);
        return kpg.generateKeyPair();
    }

    /**
     * Extract PKCS#1 RSAPublicKey DER bytes from an X.509 SubjectPublicKeyInfo DER byte array
     * (returned by {@code PublicKey.getEncoded()}), then Base64-encode it.
     * Hikvision SADP {@code exchangecode} expects PKCS#1 format ({@code MIGJAoGB...}).
     */
    public static String encodeRsaPublicKeyPkcs1Base64(byte[] spkiDer) {
        byte[] pkcs1 = extractPkcs1FromSpki(spkiDer);
        return base64Encode(pkcs1);
    }

    public static byte[] extractPkcs1FromSpki(byte[] spkiDer) {
        if (spkiDer == null || spkiDer.length < 24) {
            return spkiDer;
        }
        // Standard Java RSA X.509 SubjectPublicKeyInfo has a 22-byte header ending with 0x03 <len> 0x00
        // Parse outer SEQUENCE -> AlgorithmIdentifier SEQUENCE -> BIT STRING (0x03)
        int pos = 0;
        if (spkiDer[pos] != 0x30) {
            return spkiDer;
        }
        pos = skipTagAndLength(spkiDer, pos);
        if (pos < 0 || pos >= spkiDer.length || spkiDer[pos] != 0x30) {
            return spkiDer;
        }
        int algLen = readLength(spkiDer, pos + 1);
        int algHeaderBytes = 1 + lengthByteCount(spkiDer, pos + 1);
        pos += algHeaderBytes + algLen;
        if (pos >= spkiDer.length || spkiDer[pos] != 0x03) {
            return spkiDer;
        }
        int bitStrHeaderBytes = 1 + lengthByteCount(spkiDer, pos + 1);
        pos += bitStrHeaderBytes;
        // Skip unused-bits byte (0x00)
        if (pos < spkiDer.length && spkiDer[pos] == 0x00) {
            pos++;
        }
        return Arrays.copyOfRange(spkiDer, pos, spkiDer.length);
    }

    private static int skipTagAndLength(byte[] der, int offset) {
        if (offset + 1 >= der.length) return -1;
        return offset + 1 + lengthByteCount(der, offset + 1);
    }

    private static int lengthByteCount(byte[] der, int lenOffset) {
        int b = der[lenOffset] & 0xFF;
        if ((b & 0x80) == 0) {
            return 1;
        }
        return 1 + (b & 0x7F);
    }

    private static int readLength(byte[] der, int lenOffset) {
        int b = der[lenOffset] & 0xFF;
        if ((b & 0x80) == 0) {
            return b;
        }
        int numBytes = b & 0x7F;
        int len = 0;
        for (int i = 0; i < numBytes; i++) {
            len = (len << 8) | (der[lenOffset + 1 + i] & 0xFF);
        }
        return len;
    }

    /**
     * Decrypt the Base64 {@code <Code>} returned by SADP {@code exchangecode} using RSA/ECB/PKCS1Padding.
     */
    public static byte[] decryptExchangeCode(PrivateKey privateKey, String base64Code) throws Exception {
        byte[] cipherBytes = base64Decode(base64Code.trim());
        Cipher rsa = Cipher.getInstance("RSA/ECB/PKCS1Padding");
        rsa.init(Cipher.DECRYPT_MODE, privateKey);
        return rsa.doFinal(cipherBytes);
    }

    /**
     * Encrypt activation password using verified Hikvision SADP {@code ecb_raw16_prefix_zero}:
     * AES-128-ECB with {@code key = szRandom[0..16)} and {@code plaintext = szRandom[0..16) + pwd_zero_padded_16}.
     */
    public static String encryptActivatePassword(byte[] szRandom, String password) throws Exception {
        if (szRandom == null || szRandom.length < 16) {
            throw new IllegalArgumentException("szRandom length must be >= 16");
        }
        byte[] key = Arrays.copyOfRange(szRandom, 0, 16);
        byte[] plaintext = new byte[32];
        System.arraycopy(key, 0, plaintext, 0, 16);
        byte[] pwdBytes = password != null ? password.getBytes(StandardCharsets.UTF_8) : new byte[0];
        System.arraycopy(pwdBytes, 0, plaintext, 16, Math.min(pwdBytes.length, 16));

        Cipher aes = Cipher.getInstance("AES/ECB/NoPadding");
        aes.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "AES"));
        byte[] encrypted = aes.doFinal(plaintext);
        return base64Encode(encrypted);
    }

    /**
     * Encrypt password using AES-128-ECB for SADP {@code update} fallback.
     */
    public static String encodeMd5Base64Password(String password) throws Exception {
        MessageDigest md5 = MessageDigest.getInstance("MD5");
        byte[] digest = md5.digest((password != null ? password : "").getBytes(StandardCharsets.UTF_8));
        return base64Encode(digest);
    }

    public static String md5Hex(String input) throws Exception {
        MessageDigest md5 = MessageDigest.getInstance("MD5");
        byte[] digest = md5.digest((input != null ? input : "").getBytes(StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder(digest.length * 2);
        for (byte b : digest) {
            sb.append(Character.forDigit((b >> 4) & 0xF, 16));
            sb.append(Character.forDigit(b & 0xF, 16));
        }
        return sb.toString();
    }

    /**
     * Build an RFC 2617 HTTP Digest Authorization header from a {@code WWW-Authenticate: Digest ...} challenge.
     */
    public static String buildDigestAuthHeader(
            String wwwAuthenticate,
            String method,
            String uri,
            String username,
            String password
    ) throws Exception {
        if (wwwAuthenticate == null) return null;
        String realm = extractDigestParam(wwwAuthenticate, "realm");
        String nonce = extractDigestParam(wwwAuthenticate, "nonce");
        String qop = extractDigestParam(wwwAuthenticate, "qop");
        String opaque = extractDigestParam(wwwAuthenticate, "opaque");
        if (realm == null || nonce == null) return null;

        String ha1 = md5Hex(username + ":" + realm + ":" + password);
        String ha2 = md5Hex(method + ":" + uri);
        String nc = "00000001";
        String cnonce = "0a4f113b";

        String response;
        String qopToken = null;
        if (qop != null && !qop.isEmpty()) {
            // Pick "auth" if offered
            qopToken = qop.contains("auth") ? "auth" : qop.split(",")[0].trim();
            response = md5Hex(ha1 + ":" + nonce + ":" + nc + ":" + cnonce + ":" + qopToken + ":" + ha2);
        } else {
            response = md5Hex(ha1 + ":" + nonce + ":" + ha2);
        }

        StringBuilder sb = new StringBuilder();
        sb.append("Digest username=\"").append(username).append("\", ")
          .append("realm=\"").append(realm).append("\", ")
          .append("nonce=\"").append(nonce).append("\", ")
          .append("uri=\"").append(uri).append("\", ")
          .append("response=\"").append(response).append("\"");
        if (qopToken != null) {
            sb.append(", qop=").append(qopToken)
              .append(", nc=").append(nc)
              .append(", cnonce=\"").append(cnonce).append("\"");
        }
        if (opaque != null && !opaque.isEmpty()) {
            sb.append(", opaque=\"").append(opaque).append("\"");
        }
        return sb.toString();
    }

    private static String extractDigestParam(String header, String key) {
        java.util.regex.Matcher m = java.util.regex.Pattern
                .compile(key + "\\s*=\\s*\"([^\"]*)\"|" + key + "\\s*=\\s*([^,\\s]+)",
                        java.util.regex.Pattern.CASE_INSENSITIVE)
                .matcher(header);
        if (!m.find()) return null;
        return m.group(1) != null ? m.group(1) : m.group(2);
    }

    /**
     * Allocate {@code count} sequential IPv4 addresses starting from {@code startIp},
     * skipping network (.0) and broadcast (.255) host addresses.
     */
    public static List<String> allocateSequentialIps(String startIp, int count) {
        if (count <= 0) {
            return new ArrayList<>();
        }
        long current = ipv4ToLong(startIp);
        if (current < 0) {
            throw new IllegalArgumentException("无效的起始 IPv4 地址: " + startIp);
        }
        List<String> result = new ArrayList<>(count);
        while (result.size() < count) {
            if (current > 0xFFFFFFFFL) {
                throw new IllegalArgumentException("IPv4 地址超出范围");
            }
            int lastOctet = (int) (current & 0xFFL);
            if (lastOctet != 0 && lastOctet != 255) {
                result.add(longToIpv4(current));
            }
            current++;
        }
        return result;
    }

    public static long ipv4ToLong(String ip) {
        if (ip == null) return -1;
        String[] parts = ip.trim().split("\\.");
        if (parts.length != 4) return -1;
        long val = 0;
        for (String p : parts) {
            try {
                int octet = Integer.parseInt(p);
                if (octet < 0 || octet > 255) return -1;
                val = (val << 8) | octet;
            } catch (NumberFormatException e) {
                return -1;
            }
        }
        return val;
    }

    public static String longToIpv4(long val) {
        return ((val >> 24) & 0xFF) + "."
                + ((val >> 16) & 0xFF) + "."
                + ((val >> 8) & 0xFF) + "."
                + (val & 0xFF);
    }

    public static String base64Encode(byte[] data) {
        if (data == null || data.length == 0) return "";
        StringBuilder sb = new StringBuilder((data.length + 2) / 3 * 4);
        int i = 0;
        while (i < data.length) {
            int b0 = data[i++] & 0xFF;
            int b1 = i < data.length ? (data[i++] & 0xFF) : -1;
            int b2 = i < data.length ? (data[i++] & 0xFF) : -1;

            sb.append(B64_CHARS[b0 >> 2]);
            sb.append(B64_CHARS[((b0 & 0x03) << 4) | (b1 >= 0 ? (b1 >> 4) : 0)]);
            sb.append(b1 >= 0 ? B64_CHARS[((b1 & 0x0F) << 2) | (b2 >= 0 ? (b2 >> 6) : 0)] : '=');
            sb.append(b2 >= 0 ? B64_CHARS[b2 & 0x3F] : '=');
        }
        return sb.toString();
    }

    public static byte[] base64Decode(String s) {
        if (s == null || s.isEmpty()) return new byte[0];
        String clean = s.replaceAll("\\s+", "");
        int len = clean.length();
        if (len % 4 != 0) {
            throw new IllegalArgumentException("Invalid Base64 length");
        }
        int pad = 0;
        if (len >= 2) {
            if (clean.charAt(len - 1) == '=') pad++;
            if (clean.charAt(len - 2) == '=') pad++;
        }
        byte[] out = new byte[(len / 4) * 3 - pad];
        int outIdx = 0;
        for (int i = 0; i < len; i += 4) {
            int c0 = b64Val(clean.charAt(i));
            int c1 = b64Val(clean.charAt(i + 1));
            int c2 = clean.charAt(i + 2) == '=' ? 0 : b64Val(clean.charAt(i + 2));
            int c3 = clean.charAt(i + 3) == '=' ? 0 : b64Val(clean.charAt(i + 3));
            int triple = (c0 << 18) | (c1 << 12) | (c2 << 6) | c3;
            out[outIdx++] = (byte) ((triple >> 16) & 0xFF);
            if (clean.charAt(i + 2) != '=') out[outIdx++] = (byte) ((triple >> 8) & 0xFF);
            if (clean.charAt(i + 3) != '=') out[outIdx++] = (byte) (triple & 0xFF);
        }
        return out;
    }

    private static int b64Val(char c) {
        if (c >= 'A' && c <= 'Z') return c - 'A';
        if (c >= 'a' && c <= 'z') return c - 'a' + 26;
        if (c >= '0' && c <= '9') return c - '0' + 52;
        if (c == '+') return 62;
        if (c == '/') return 63;
        throw new IllegalArgumentException("Invalid Base64 char: " + c);
    }
}
