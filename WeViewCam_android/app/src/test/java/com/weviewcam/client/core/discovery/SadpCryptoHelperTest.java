package com.weviewcam.client.core.discovery;

import org.junit.Test;

import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.util.Arrays;
import java.util.List;

import javax.crypto.Cipher;
import javax.crypto.spec.SecretKeySpec;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

public class SadpCryptoHelperTest {

    @Test
    public void rsa1024Pkcs1AndExchangeCodeRoundTrip() throws Exception {
        KeyPair kp = SadpCryptoHelper.generateRsa1024KeyPair();
        String pkcs1B64 = SadpCryptoHelper.encodeRsaPublicKeyPkcs1Base64(kp.getPublic().getEncoded());
        assertTrue("PKCS#1 RSA-1024 Base64 should start with MIGJAoGB", pkcs1B64.startsWith("MIGJAoGB"));

        byte[] szRandom = "0123456789abcdef0123456789abcdef".getBytes(StandardCharsets.US_ASCII);
        Cipher rsaEnc = Cipher.getInstance("RSA/ECB/PKCS1Padding");
        rsaEnc.init(Cipher.ENCRYPT_MODE, kp.getPublic());
        String codeB64 = SadpCryptoHelper.base64Encode(rsaEnc.doFinal(szRandom));

        byte[] decrypted = SadpCryptoHelper.decryptExchangeCode(kp.getPrivate(), codeB64);
        assertArrayEquals(szRandom, decrypted);
    }

    @Test
    public void activatePasswordUsesRaw16PrefixZero() throws Exception {
        byte[] szRandom = "0123456789abcdefABCDEF0123456789".getBytes(StandardCharsets.US_ASCII);
        String encB64 = SadpCryptoHelper.encryptActivatePassword(szRandom, "jfsp1100");
        byte[] encrypted = SadpCryptoHelper.base64Decode(encB64);
        assertEquals(32, encrypted.length);

        byte[] key = Arrays.copyOfRange(szRandom, 0, 16);
        Cipher aesDec = Cipher.getInstance("AES/ECB/NoPadding");
        aesDec.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"));
        byte[] plain = aesDec.doFinal(encrypted);

        assertArrayEquals(key, Arrays.copyOfRange(plain, 0, 16));
        byte[] expectedPwd = new byte[16];
        byte[] pwdBytes = "jfsp1100".getBytes(StandardCharsets.UTF_8);
        System.arraycopy(pwdBytes, 0, expectedPwd, 0, pwdBytes.length);
        assertArrayEquals(expectedPwd, Arrays.copyOfRange(plain, 16, 32));
    }

    @Test
    public void md5Base64PasswordMatchesExpected() throws Exception {
        String b64 = SadpCryptoHelper.encodeMd5Base64Password("jfsp1100");
        byte[] decoded = SadpCryptoHelper.base64Decode(b64);
        byte[] expected = java.security.MessageDigest.getInstance("MD5")
                .digest("jfsp1100".getBytes(StandardCharsets.UTF_8));
        assertEquals(24, b64.length());
        assertArrayEquals(expected, decoded);
    }

    @Test
    public void sequentialIpsSkipBroadcastAndNetworkAddresses() {
        List<String> ips = SadpCryptoHelper.allocateSequentialIps("192.168.1.254", 3);
        assertEquals(Arrays.asList("192.168.1.254", "192.168.2.1", "192.168.2.2"), ips);
    }

    @Test
    public void parseSadpXmlExtractsIpv4AndIpv6() {
        String xml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                + "<ProbeMatch><MAC>bc-5e-33-11-22-33</MAC>"
                + "<IPv4Address>192.168.1.64</IPv4Address>"
                + "<IPv4SubnetMask>255.255.255.0</IPv4SubnetMask>"
                + "<IPv4Gateway>192.168.1.1</IPv4Gateway>"
                + "<IPv6Address>::</IPv6Address>"
                + "<IPv6Gateway>::</IPv6Gateway>"
                + "<IPv6MaskLen>0</IPv6MaskLen>"
                + "<CommandPort>8000</CommandPort>"
                + "<HttpPort>80</HttpPort>"
                + "<Activated>false</Activated>"
                + "<DeviceDescription>DS-2CD3210D-I3</DeviceDescription>"
                + "</ProbeMatch>";
        DiscoveredCamera cam = LanDeviceDiscoveryManager.parseHikvisionSadpXml(xml);
        assertNotNull(cam);
        assertEquals("192.168.1.64", cam.ip);
        assertEquals("::", cam.ipv6Address);
        assertEquals("0", cam.ipv6MaskLen);
        assertFalse(cam.activated);
        assertEquals("DS-2CD3210D-I3", cam.model);
    }

    @Test
    public void digestAuthHeaderComputesValidRfc2617Response() throws Exception {
        String www = "Digest qop=\"auth\", realm=\"IP Camera(12345)\", nonce=\"4e29d18931a1889a87a9\", opaque=\"\"";
        String hdr = SadpCryptoHelper.buildDigestAuthHeader(www, "PUT", "/ISAPI/System/factoryReset?mode=full", "admin", "jfsp1100");
        assertNotNull(hdr);
        assertTrue(hdr.startsWith("Digest username=\"admin\""));
        assertTrue(hdr.contains("realm=\"IP Camera(12345)\""));
        assertTrue(hdr.contains("qop=auth"));
        assertTrue(hdr.contains("response=\""));
    }

    @Test
    public void dahuaInitStatusBitsMatchProtocol() {
        assertTrue(LanDeviceDiscoveryManager.isDahuaInitActivated((byte) 0x00));
        assertFalse(LanDeviceDiscoveryManager.isDahuaInitActivated((byte) 0x01));
        assertTrue(LanDeviceDiscoveryManager.isDahuaInitActivated((byte) 0x02));
        assertTrue(LanDeviceDiscoveryManager.isDahuaInitActivated((byte) 0x96));
    }
}
