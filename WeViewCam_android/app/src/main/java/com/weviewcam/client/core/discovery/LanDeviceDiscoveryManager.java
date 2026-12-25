package com.weviewcam.client.core.discovery;

import android.content.Context;
import android.net.wifi.WifiManager;

import com.company.NetSDK.CtrlType;
import com.company.NetSDK.DEVICE_NET_INFO_EX;
import com.company.NetSDK.EM_LOGIN_SPAC_CAP_TYPE;
import com.company.NetSDK.INetSDK;
import com.company.NetSDK.NET_CTRL_RESTORE_DEFAULT;
import com.company.NetSDK.NET_IN_INIT_DEVICE_ACCOUNT;
import com.company.NetSDK.NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY;
import com.company.NetSDK.NET_OUT_INIT_DEVICE_ACCOUNT;
import com.company.NetSDK.NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY;
import com.hcnetsdk.jna.HCNetSDKByJNA;
import com.hcnetsdk.jna.HCNetSDKJNAInstance;
import com.hikvision.netsdk.HCNetSDK;
import com.hikvision.netsdk.NET_DVR_IPCHANINFO;
import com.hikvision.netsdk.NET_DVR_IPDEVINFO_V31;
import com.hikvision.netsdk.NET_DVR_IPPARACFG_V40;
import com.sun.jna.Structure;
import com.weviewcam.client.core.logger.AppLogger;
import com.weviewcam.client.core.model.DeviceInfo;
import com.weviewcam.client.core.model.ProtocolType;
import com.weviewcam.client.core.network.EthernetNetworkHelper;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.MulticastSocket;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Multi-protocol camera discovery, activation, IP modification, factory reset,
 * and NVR mounting manager supporting Type-C USB Ethernet direct connection.
 */
public class LanDeviceDiscoveryManager {

    private static final String MODULE = "LanDiscovery";
    private static final String SADP_MULTICAST_IP = "239.255.255.250";
    private static final int SADP_PORT = 37020;
    private static final String ONVIF_MULTICAST_IP = "239.255.255.250";
    private static final int ONVIF_PORT = 3702;

    public interface LogListener {
        void onLog(String message);
    }

    public static final class OperationResult {
        public final boolean success;
        public final String message;

        public OperationResult(boolean success, String message) {
            this.success = success;
            this.message = message;
        }
    }

    private volatile LogListener logListener;
    private volatile Context appContext;

    public void setContext(Context context) {
        this.appContext = context != null ? context.getApplicationContext() : null;
    }

    private boolean isEn() {
        return com.weviewcam.client.core.util.LocaleManager.isEnglish(appContext);
    }

    private String t(String zh, String en) {
        return isEn() ? en : zh;
    }

    public void setLogListener(LogListener listener) {
        this.logListener = listener;
    }

    private void log(String msg) {
        AppLogger.i(MODULE, msg);
        LogListener listener = this.logListener;
        if (listener != null) {
            listener.onLog(msg);
        }
    }

    public List<DiscoveredCamera> scanAll(Context context, EthernetNetworkHelper ethHelper, int timeoutMs) {
        if (context != null) setContext(context);
        Map<String, DiscoveredCamera> found = new LinkedHashMap<>();
        WifiManager.MulticastLock lock = acquireMulticastLock(context);

        boolean boundProcess = false;
        if (ethHelper != null && ethHelper.isEthernetConnected()) {
            boundProcess = ethHelper.bindProcessToEthernet(true);
        }

        try {
            log(t("[Scan] 开始多协议局域网搜索 (SADP + Dahua + ONVIF)...",
                    "[Scan] Starting multi-protocol LAN discovery (SADP + Dahua + ONVIF)..."));
            // 1. Hikvision SADP (UDP 239.255.255.250:37020)
            List<DiscoveredCamera> sadpList = discoverHikvisionSadp(ethHelper, Math.max(1500, timeoutMs / 2));
            for (DiscoveredCamera cam : sadpList) {
                found.put(cam.getUniqueKey(), cam);
            }
            log(t("[SADP] 搜索命中 " + sadpList.size() + " 台设备",
                    "[SADP] Found " + sadpList.size() + " device(s)"));

            // 2. Dahua NetSDK SearchDevices
            List<DiscoveredCamera> dahuaList = discoverDahua(Math.max(1500, timeoutMs / 2));
            for (DiscoveredCamera cam : dahuaList) {
                String k = cam.getUniqueKey();
                if (!found.containsKey(k)) {
                    found.put(k, cam);
                }
            }
            log(t("[Dahua] 搜索命中 " + dahuaList.size() + " 台设备",
                    "[Dahua] Found " + dahuaList.size() + " device(s)"));

            // 3. ONVIF WS-Discovery (UDP 239.255.255.250:3702)
            List<DiscoveredCamera> onvifList = discoverOnvif(ethHelper, Math.max(1200, timeoutMs / 2));
            for (DiscoveredCamera cam : onvifList) {
                boolean duplicateIp = false;
                for (DiscoveredCamera existing : found.values()) {
                    if (existing.ip != null && existing.ip.equals(cam.ip)) {
                        duplicateIp = true;
                        break;
                    }
                }
                if (!duplicateIp) {
                    found.put(cam.getUniqueKey(), cam);
                }
            }
            log(t("[ONVIF] 搜索命中 " + onvifList.size() + " 台设备，总计去重后 " + found.size() + " 台",
                    "[ONVIF] Found " + onvifList.size() + " device(s); total unique: " + found.size()));
        } finally {
            if (boundProcess && ethHelper != null) {
                ethHelper.bindProcessToEthernet(false);
            }
            releaseMulticastLock(lock);
        }

        return new ArrayList<>(found.values());
    }

    public List<DiscoveredCamera> discoverHikvisionSadp(EthernetNetworkHelper ethHelper, int timeoutMs) {
        Map<String, DiscoveredCamera> dedup = new LinkedHashMap<>();
        String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
        String probeXml = "<?xml version=\"1.0\" encoding=\"utf-8\"?><Probe><Uuid>" + uuid + "</Uuid><Types>inquiry</Types></Probe>";
        byte[] probeBytes = probeXml.getBytes(StandardCharsets.UTF_8);

        MulticastSocket rxSocket = null;
        MulticastSocket txSocket = null;
        try {
            rxSocket = createSadpMulticastRxSocket(ethHelper, 220);
            txSocket = createBoundMulticastSocket(ethHelper, 120);
            InetAddress group = InetAddress.getByName(SADP_MULTICAST_IP);
            txSocket.send(new DatagramPacket(probeBytes, probeBytes.length, group, SADP_PORT));
            try {
                txSocket.setBroadcast(true);
                txSocket.send(new DatagramPacket(probeBytes, probeBytes.length, InetAddress.getByName("255.255.255.255"), SADP_PORT));
            } catch (Throwable ignored) {
            }

            long deadline = System.currentTimeMillis() + timeoutMs;
            byte[] buf = new byte[8192];
            while (System.currentTimeMillis() < deadline) {
                for (MulticastSocket sock : new MulticastSocket[]{rxSocket, txSocket}) {
                    if (sock == null) continue;
                    try {
                        DatagramPacket resp = new DatagramPacket(buf, buf.length);
                        sock.receive(resp);
                        String xml = new String(resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8);
                        DiscoveredCamera cam = parseHikvisionSadpXml(xml);
                        if (cam != null) {
                            if (cam.ip.isEmpty() && resp.getAddress() != null) {
                                cam.ip = resp.getAddress().getHostAddress();
                            }
                            dedup.put(cam.getUniqueKey(), cam);
                        }
                    } catch (SocketTimeoutException ignored) {
                    }
                }
            }
        } catch (Throwable t) {
            AppLogger.d(MODULE, "discoverHikvisionSadp err=" + t.getMessage());
            log(t("[SADP] 扫描异常: " + t.getMessage(), "[SADP] Scan error: " + t.getMessage()));
        } finally {
            closeQuietly(rxSocket);
            closeQuietly(txSocket);
        }
        return new ArrayList<>(dedup.values());
    }

    public List<DiscoveredCamera> discoverOnvif(EthernetNetworkHelper ethHelper, int timeoutMs) {
        List<DiscoveredCamera> list = new ArrayList<>();
        String msgId = "urn:uuid:" + UUID.randomUUID();
        String probeXml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                + "<e:Envelope xmlns:e=\"http://www.w3.org/2003/05/soap-envelope\" "
                + "xmlns:w=\"http://schemas.xmlsoap.org/ws/2004/08/addressing\" "
                + "xmlns:d=\"http://schemas.xmlsoap.org/ws/2005/04/discovery\" "
                + "xmlns:dn=\"http://www.onvif.org/ver10/network/wsdl\">"
                + "<e:Header><w:MessageID>" + msgId + "</w:MessageID>"
                + "<w:To e:mustUnderstand=\"true\">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
                + "<w:Action a:mustUnderstand=\"true\" xmlns:a=\"http://schemas.xmlsoap.org/ws/2004/08/addressing\">"
                + "http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
                + "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>";
        byte[] probeBytes = probeXml.getBytes(StandardCharsets.UTF_8);

        MulticastSocket socket = null;
        try {
            socket = createBoundMulticastSocket(ethHelper, 350);
            InetAddress group = InetAddress.getByName(ONVIF_MULTICAST_IP);
            socket.send(new DatagramPacket(probeBytes, probeBytes.length, group, ONVIF_PORT));

            long deadline = System.currentTimeMillis() + timeoutMs;
            byte[] buf = new byte[16384];
            while (System.currentTimeMillis() < deadline) {
                try {
                    DatagramPacket resp = new DatagramPacket(buf, buf.length);
                    socket.receive(resp);
                    String xml = new String(resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8);
                    DiscoveredCamera cam = parseOnvifProbeMatchXml(xml);
                    if (cam != null) {
                        if (cam.ip.isEmpty() && resp.getAddress() != null) {
                            cam.ip = resp.getAddress().getHostAddress();
                        }
                        list.add(cam);
                    }
                } catch (SocketTimeoutException ignored) {
                }
            }
        } catch (Throwable t) {
            AppLogger.d(MODULE, "discoverOnvif err=" + t.getMessage());
        } finally {
            closeQuietly(socket);
        }
        return list;
    }

    public static boolean isDahuaInitActivated(byte byInitStatus) {
        int initBits = byInitStatus & 0x03;
        return initBits != 1;
    }

    private synchronized boolean ensureDahuaSdk() {
        try {
            return com.weviewcam.client.adapters.dahua.DahuaAdapter.initSdkOnce();
        } catch (Throwable t) {
            log(t("[Dahua] SDK 初始化失败: " + t.getMessage(), "[Dahua] SDK init failed: " + t.getMessage()));
            return false;
        }
    }

    public List<DiscoveredCamera> discoverDahua(int timeoutMs) {
        List<DiscoveredCamera> list = new ArrayList<>();
        try {
            ensureDahuaSdk();
            long handle = INetSDK.StartSearchDevices(devInfo -> {
                if (devInfo == null) return;
                DiscoveredCamera cam = new DiscoveredCamera();
                cam.protocol = ProtocolType.DAHUA;
                cam.discoverySource = "DAHUA";
                cam.ip = decodeCBytes(devInfo.szIP);
                cam.port = devInfo.nPort > 0 ? devInfo.nPort : 37777;
                cam.httpPort = devInfo.nHttpPort > 0 ? devInfo.nHttpPort : 80;
                cam.subnetMask = decodeCBytes(devInfo.szSubmask);
                if (cam.subnetMask.isEmpty()) cam.subnetMask = "255.255.255.0";
                cam.gateway = decodeCBytes(devInfo.szGateway);
                cam.mac = decodeCBytes(devInfo.szMac);
                cam.serialNumber = decodeCBytes(devInfo.szSerialNo);
                cam.model = decodeCBytes(devInfo.szDetailType);
                if (cam.model.isEmpty()) cam.model = decodeCBytes(devInfo.szDeviceType);
                cam.firmware = decodeCBytes(devInfo.szDevSoftVersion);
                int initBits = devInfo.byInitStatus & 0x03;
                cam.activated = isDahuaInitActivated(devInfo.byInitStatus);
                cam.dhcpEnabled = devInfo.bDhcpEn;
                cam.rawHandle = devInfo;
                log(String.format(Locale.US, t("[Dahua] 发现 %s (%s) byInitStatus=0x%02x initBits=%d activated=%s",
                        "[Dahua] Discovered %s (%s) byInitStatus=0x%02x initBits=%d activated=%s"),
                        cam.ip, cam.mac, devInfo.byInitStatus & 0xFF, initBits, cam.activated));
                synchronized (list) {
                    list.add(cam);
                }
            });
            if (handle != 0) {
                Thread.sleep(Math.max(800, timeoutMs));
                INetSDK.StopSearchDevices(handle);
            }
        } catch (Throwable t) {
            AppLogger.d(MODULE, "discoverDahua err=" + t.getMessage());
        }
        return list;
    }

    public OperationResult activateCamera(EthernetNetworkHelper ethHelper, DiscoveredCamera cam, String adminPassword) {
        if (cam == null) {
            return new OperationResult(false, t("设备信息为空", "Device info is empty"));
        }
        if (adminPassword == null || adminPassword.length() < 8) {
            return new OperationResult(false, t("激活密码至少需要 8 位字符", "Password must be at least 8 characters"));
        }

        boolean boundProcess = false;
        if (ethHelper != null && ethHelper.isEthernetConnected()) {
            boundProcess = ethHelper.bindProcessToEthernet(true);
        }

        try {
            if (cam.protocol == ProtocolType.DAHUA && (cam.rawHandle instanceof DEVICE_NET_INFO_EX || (cam.mac != null && !cam.mac.isEmpty()))) {
                ensureDahuaSdk();
                DEVICE_NET_INFO_EX info = cam.rawHandle instanceof DEVICE_NET_INFO_EX
                        ? (DEVICE_NET_INFO_EX) cam.rawHandle : null;
                NET_IN_INIT_DEVICE_ACCOUNT in = new NET_IN_INIT_DEVICE_ACCOUNT();
                copyToCBytes("admin", in.szUserName);
                copyToCBytes(adminPassword, in.szPwd);
                if (info != null) {
                    in.szMac = info.szMac;
                    in.byPwdResetWay = info.byPwdResetWay;
                } else {
                    copyToCBytes(cam.mac, in.szMac);
                    in.byPwdResetWay = 0;
                }
                NET_OUT_INIT_DEVICE_ACCOUNT out = new NET_OUT_INIT_DEVICE_ACCOUNT();
                boolean ok = INetSDK.InitDevAccount(in, out, 5000, null);
                if (ok) {
                    cam.activated = true;
                    log(t("[Dahua] 激活成功: " + cam.ip, "[Dahua] Activated: " + cam.ip));
                    return new OperationResult(true, t("大华/乐橙设备激活成功", "Dahua/Imou device activated"));
                }
                int err = INetSDK.GetLastError();
                log(t("[Dahua] 激活失败: err=" + err, "[Dahua] Activation failed: err=" + err));
                return new OperationResult(false, t("大华/乐橙激活失败 (err=" + err + ")", "Dahua/Imou activation failed (err=" + err + ")"));
            }

            // 1. Hikvision SADP encrypted activation (exchangecode RSA-1024 + AES-128-ECB)
            try {
                KeyPair kp = SadpCryptoHelper.generateRsa1024KeyPair();
                byte[] szRandom = exchangeSadpCode(ethHelper, cam.mac, kp);
                if (szRandom != null && szRandom.length >= 16) {
                    String encPwd = SadpCryptoHelper.encryptActivatePassword(szRandom, adminPassword);
                    String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
                    String xml = "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                            + "<Probe><Uuid>" + uuid + "</Uuid>"
                            + "<MAC>" + escXml(cam.mac) + "</MAC>"
                            + "<Types>activate</Types>"
                            + "<Password>" + escXml(encPwd) + "</Password>"
                            + "</Probe>";
                    String resp = sendSadpCommand(ethHelper, xml, uuid, 3500);
                    if (isSadpSuccess(resp) || (resp != null && resp.contains("<Activated>true</Activated>"))) {
                        cam.activated = true;
                        log(t("[SADP] 海康设备 " + cam.ip + " 加密握手激活成功", "[SADP] Hikvision " + cam.ip + " activated (encrypted)"));
                        return new OperationResult(true, t("海康设备加密激活成功", "Hikvision device activated (encrypted)"));
                    }
                    log(t("[SADP] 加密激活返回未确认: " + summarizeXmlResult(resp), "[SADP] Encrypted activation unconfirmed: " + summarizeXmlResult(resp)));
                }
            } catch (Throwable t) {
                log(t("[SADP] exchangecode 握手异常，尝试兼容模式: " + t.getMessage(), "[SADP] exchangecode error, trying fallback: " + t.getMessage()));
            }

            // 2. Fallback: legacy plaintext SADP activate
            String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
            String xml = "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                    + "<Probe><Uuid>" + uuid + "</Uuid>"
                    + "<Types>activate</Types>"
                    + "<MAC>" + escXml(cam.mac) + "</MAC>"
                    + "<Password>" + escXml(adminPassword) + "</Password>"
                    + "<PW>" + escXml(adminPassword) + "</PW>"
                    + "</Probe>";
            String resp = sendSadpCommand(ethHelper, xml, uuid, 3500);
            if (isSadpSuccess(resp) || (resp != null && resp.contains("<Activated>true</Activated>"))) {
                cam.activated = true;
                log(t("[SADP] 海康设备 " + cam.ip + " 兼容模式激活成功", "[SADP] Hikvision " + cam.ip + " activated (legacy)"));
                return new OperationResult(true, t("海康设备激活成功", "Hikvision device activated"));
            }
            return new OperationResult(false, t("海康激活失败（密码需 8-16 位且含数字/字母/符号中至少两类；请查看底部诊断日志）",
                    "Hikvision activation failed (password needs 8-16 chars with >=2 types; check diagnostic log)"));
        } finally {
            if (boundProcess && ethHelper != null) {
                ethHelper.bindProcessToEthernet(false);
            }
        }
    }

    public OperationResult modifyCameraIp(
            EthernetNetworkHelper ethHelper,
            DiscoveredCamera cam,
            String newIp,
            String subnetMask,
            String gateway,
            String adminPassword
    ) {
        if (cam == null) return new OperationResult(false, t("设备信息为空", "Device info is empty"));
        if (newIp == null || newIp.trim().isEmpty()) return new OperationResult(false, t("新 IP 不能为空", "New IP cannot be empty"));
        String targetIp = newIp.trim();
        String mask = (subnetMask == null || subnetMask.trim().isEmpty()) ? "255.255.255.0" : subnetMask.trim();
        String gw = gateway == null ? "" : gateway.trim();
        String pwd = adminPassword != null ? adminPassword : "";

        boolean boundProcess = false;
        if (ethHelper != null && ethHelper.isEthernetConnected()) {
            boundProcess = ethHelper.bindProcessToEthernet(true);
        }

        try {
            if (cam.protocol == ProtocolType.DAHUA && (cam.rawHandle instanceof DEVICE_NET_INFO_EX || (cam.mac != null && !cam.mac.isEmpty()))) {
                ensureDahuaSdk();
                DEVICE_NET_INFO_EX info = cam.rawHandle instanceof DEVICE_NET_INFO_EX
                        ? (DEVICE_NET_INFO_EX) cam.rawHandle
                        : new DEVICE_NET_INFO_EX();
                if (!(cam.rawHandle instanceof DEVICE_NET_INFO_EX)) {
                    copyToCBytes(cam.mac, info.szMac);
                    info.nPort = cam.port > 0 ? cam.port : 37777;
                    info.nHttpPort = cam.httpPort > 0 ? cam.httpPort : 80;
                }
                info.iIPVersion = 4;
                copyToCBytes(targetIp, info.szIP);
                copyToCBytes(mask, info.szSubmask);
                if (!gw.isEmpty()) copyToCBytes(gw, info.szGateway);
                copyToCBytes("admin", info.szUserName);
                copyToCBytes(pwd, info.szPassWord);
                info.bNewWordLen = true;
                copyToCBytes(pwd, info.szNewPassWord);
                info.bDhcpEn = false;
                boolean ok = INetSDK.ModifyDevice(info, 5000);
                if (ok) {
                    cam.ip = targetIp;
                    cam.subnetMask = mask;
                    cam.gateway = gw;
                    cam.dhcpEnabled = false;
                    log(t("[Dahua] 改 IP 成功: " + cam.ip, "[Dahua] IP updated: " + cam.ip));
                    return new OperationResult(true, t("大华/乐橙设备改 IP 成功: " + cam.ip, "Dahua/Imou IP updated: " + cam.ip));
                }
                int err = INetSDK.GetLastError();
                log(t("[Dahua] 改 IP 失败: err=" + err, "[Dahua] IP modify failed: err=" + err));
                return new OperationResult(false, t("大华/乐橙改 IP 失败 (err=" + err + ")", "Dahua/Imou IP modify failed (err=" + err + ")"));
            }

            // 1. Hikvision SADP update with Base64(MD5(password)) + PWErrorParse
            try {
                String md5B64 = SadpCryptoHelper.encodeMd5Base64Password(pwd);
                String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
                String xml = buildSadpUpdateXml(uuid, cam, md5B64, targetIp, mask, gw, true);
                String resp = sendSadpCommand(ethHelper, xml, uuid, 3500);
                if (isSadpSuccess(resp)) {
                    cam.ip = targetIp;
                    cam.subnetMask = mask;
                    cam.gateway = gw;
                    log(t("[SADP] MD5-Base64 改 IP 成功: " + cam.ip, "[SADP] MD5-Base64 IP updated: " + cam.ip));
                    return new OperationResult(true, t("海康设备改 IP 成功: " + cam.ip, "Hikvision IP updated: " + cam.ip));
                }
                log(t("[SADP] MD5-Base64 改 IP 未成功: " + summarizeXmlResult(resp), "[SADP] MD5-Base64 IP modify failed: " + summarizeXmlResult(resp)));
            } catch (Throwable t) {
                log(t("[SADP] MD5-Base64 改 IP 异常: " + t.getMessage(), "[SADP] MD5-Base64 IP modify error: " + t.getMessage()));
            }

            // 2. Fallback: SADP exchangecode + AES-128-ECB encrypted update
            try {
                KeyPair kp = SadpCryptoHelper.generateRsa1024KeyPair();
                byte[] szRandom = exchangeSadpCode(ethHelper, cam.mac, kp);
                if (szRandom != null && szRandom.length >= 16) {
                    String encPwd = SadpCryptoHelper.encryptActivatePassword(szRandom, pwd);
                    String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
                    String xml = buildSadpUpdateXml(uuid, cam, encPwd, targetIp, mask, gw, false);
                    String resp = sendSadpCommand(ethHelper, xml, uuid, 3500);
                    if (isSadpSuccess(resp)) {
                        cam.ip = targetIp;
                        cam.subnetMask = mask;
                        cam.gateway = gw;
                        log(t("[SADP] exchangecode 加密改 IP 成功: " + cam.ip, "[SADP] Encrypted IP updated: " + cam.ip));
                        return new OperationResult(true, t("海康设备改 IP 成功: " + cam.ip, "Hikvision IP updated: " + cam.ip));
                    }
                }
            } catch (Throwable t) {
                log(t("[SADP] exchangecode 改 IP 异常: " + t.getMessage(), "[SADP] exchangecode IP modify error: " + t.getMessage()));
            }

            // 3. Fallback: ISAPI HTTP PUT (same-subnet fallback with Digest Auth)
            if (cam.ip != null && !cam.ip.isEmpty() && !pwd.isEmpty()) {
                OperationResult isapiRes = modifyIpViaIsapi(ethHelper, cam, targetIp, mask, gw, "admin", pwd);
                if (isapiRes.success) {
                    cam.ip = targetIp;
                    cam.subnetMask = mask;
                    cam.gateway = gw;
                    return isapiRes;
                }
            }

            return new OperationResult(false, t("改 IP 未收到成功响应，请检查管理员密码是否正确",
                    "No success response for IP change; verify admin password"));
        } finally {
            if (boundProcess && ethHelper != null) {
                ethHelper.bindProcessToEthernet(false);
            }
        }
    }

    public OperationResult batchModifyIps(
            EthernetNetworkHelper ethHelper,
            List<DiscoveredCamera> cameras,
            String startIp,
            String subnetMask,
            String gateway,
            String adminPassword
    ) {
        if (cameras == null || cameras.isEmpty()) {
            return new OperationResult(false, t("未选择任何设备", "No devices selected"));
        }
        List<String> targetIps;
        try {
            targetIps = SadpCryptoHelper.allocateSequentialIps(startIp, cameras.size());
        } catch (IllegalArgumentException e) {
            return new OperationResult(false, e.getMessage());
        }

        int okCount = 0;
        StringBuilder detail = new StringBuilder();
        for (int i = 0; i < cameras.size(); i++) {
            DiscoveredCamera cam = cameras.get(i);
            String assignedIp = targetIps.get(i);
            OperationResult r = modifyCameraIp(ethHelper, cam, assignedIp, subnetMask, gateway, adminPassword);
            if (r.success) {
                okCount++;
            } else {
                detail.append(cam.ip).append(" -> ").append(assignedIp).append(": ").append(r.message).append("\n");
            }
        }
        String summary = t("批量改 IP 完成: 成功 " + okCount + "/" + cameras.size()
                + (detail.length() > 0 ? "\n失败明细:\n" + detail : ""),
                "Batch IP complete: " + okCount + "/" + cameras.size() + " succeeded"
                        + (detail.length() > 0 ? "\nFailures:\n" + detail : ""));
        return new OperationResult(okCount == cameras.size(), summary);
    }

    public OperationResult factoryResetCamera(EthernetNetworkHelper ethHelper, DiscoveredCamera cam, String adminPassword) {
        if (cam == null) return new OperationResult(false, t("设备信息为空", "Device info is empty"));
        if (cam.ip == null || cam.ip.isEmpty()) return new OperationResult(false, t("设备 IP 为空，无法执行恢复出厂", "Device IP is empty; cannot factory reset"));
        String pwd = adminPassword != null ? adminPassword : "";

        boolean boundProcess = false;
        if (ethHelper != null && ethHelper.isEthernetConnected()) {
            boundProcess = ethHelper.bindProcessToEthernet(true);
        }

        try {
            if (cam.protocol == ProtocolType.HIKVISION) {
                // 1. Try HCNetSDK NET_DVR_RemoteControl(3420, CompleteRestoreInfo) for TRUE full factory reset
                int userId = loginHikvision(cam.ip, cam.port > 0 ? cam.port : 8000, "admin", pwd);
                boolean softRestoreFallback = false;
                if (userId >= 0) {
                    try {
                        CompleteRestoreInfo info = new CompleteRestoreInfo();
                        info.dwSize = info.size();
                        info.dwChannel = 1;
                        info.write();
                        boolean fullOk = HCNetSDKJNAInstance.getInstance().NET_DVR_RemoteControl(
                                userId, 3420, info.getPointer(), info.size());
                        int err = HCNetSDKJNAInstance.getInstance().NET_DVR_GetLastError();
                        log(t("[Reset] HCNetSDK RemoteControl(3420 完全恢复) ok=" + fullOk + " err=" + err,
                                "[Reset] HCNetSDK RemoteControl(3420 full) ok=" + fullOk + " err=" + err));
                        if (fullOk) {
                            return new OperationResult(true, t("已下发完全恢复出厂指令（设备将重启并恢复未激活状态）",
                                    "Full factory reset sent (device will reboot to unactivated state)"));
                        }
                        softRestoreFallback = true;
                    } finally {
                        HCNetSDKJNAInstance.getInstance().NET_DVR_Logout(userId);
                    }
                } else {
                    int err = HCNetSDKJNAInstance.getInstance().NET_DVR_GetLastError();
                    log(t("[Reset] HCNetSDK 登录失败 (" + cam.ip + ", err=" + err + ")，尝试 ISAPI Digest...",
                            "[Reset] HCNetSDK login failed (" + cam.ip + ", err=" + err + "), trying ISAPI Digest..."));
                }

                // 2. Try ISAPI full factory reset endpoints (Digest Auth)
                int httpPort = cam.httpPort > 0 ? cam.httpPort : 80;
                String[] endpoints = new String[]{
                        "/ISAPI/System/factoryReset?mode=full",
                        "/ISAPI/System/factoryDefault?type=full",
                        "/ISAPI/System/factoryReset?mode=basic"
                };
                String lastErr = "";
                for (String ep : endpoints) {
                    OperationResult isapiRes = isapiPut(ethHelper, cam.ip, httpPort, ep, "", "admin", pwd);
                    log("[Reset] ISAPI PUT " + ep + " -> " + isapiRes.message);
                    if (isapiRes.success) {
                        return new OperationResult(true, t("ISAPI 已触发完全恢复出厂设置（设备将重启）",
                                "ISAPI triggered full factory reset (device rebooting)"));
                    }
                    lastErr = isapiRes.message;
                }

                // 3. Last resort: NET_DVR_RestoreConfig (soft restore - may keep IP/password on some models)
                if (softRestoreFallback) {
                    int uid2 = loginHikvision(cam.ip, cam.port > 0 ? cam.port : 8000, "admin", pwd);
                    if (uid2 >= 0) {
                        try {
                            boolean softOk = HCNetSDK.getInstance().NET_DVR_RestoreConfig(uid2);
                            int err2 = HCNetSDKJNAInstance.getInstance().NET_DVR_GetLastError();
                            log(t("[Reset] HCNetSDK NET_DVR_RestoreConfig(简单恢复) ok=" + softOk + " err=" + err2,
                                    "[Reset] HCNetSDK NET_DVR_RestoreConfig ok=" + softOk + " err=" + err2));
                            if (softOk) {
                                return new OperationResult(true, t("已执行参数恢复（该机型不支持远程完全恢复，IP/密码可能保留）",
                                        "Config restored (full remote reset unsupported; IP/password may persist)"));
                            }
                        } finally {
                            HCNetSDKJNAInstance.getInstance().NET_DVR_Logout(uid2);
                        }
                    }
                }
                return new OperationResult(false, t("恢复出厂失败 (" + lastErr + "；请确保相机与手机在同一网段且密码正确)",
                        "Factory reset failed (" + lastErr + "; check subnet and password)"));
            }

            if (cam.protocol == ProtocolType.DAHUA) {
                return factoryResetDahua(ethHelper, cam, pwd);
            }

            return new OperationResult(false, t("当前协议暂不支持一键恢复出厂（仅支持海康与大华/乐橙设备）",
                    "Factory reset unsupported for this protocol (Hikvision/Dahua only)"));
        } finally {
            if (boundProcess && ethHelper != null) {
                ethHelper.bindProcessToEthernet(false);
            }
        }
    }

    public OperationResult mountCamerasToNvr(
            EthernetNetworkHelper ethHelper,
            DeviceInfo nvrDevice,
            List<DiscoveredCamera> cameras,
            String camUser,
            String camPass
    ) {
        if (nvrDevice == null || nvrDevice.getIp() == null || nvrDevice.getIp().isEmpty()) {
            return new OperationResult(false, t("目标 NVR 设备无效", "Invalid target NVR"));
        }
        if (cameras == null || cameras.isEmpty()) {
            return new OperationResult(false, t("未选择要挂载的相机", "No cameras selected"));
        }
        if (nvrDevice.getProtocol() != ProtocolType.HIKVISION) {
            return new OperationResult(false, t("目前仅支持海康 NVR 一键挂载通道", "Only Hikvision NVR mounting is supported"));
        }

        boolean boundProcess = false;
        if (ethHelper != null && ethHelper.isEthernetConnected()) {
            boundProcess = ethHelper.bindProcessToEthernet(true);
        }

        int nvrUserId = -1;
        try {
            int nvrPort = nvrDevice.getPort() > 0 ? nvrDevice.getPort() : 8000;
            nvrUserId = loginHikvision(nvrDevice.getIp(), nvrPort, nvrDevice.getUsername(), nvrDevice.getPassword());
            if (nvrUserId < 0) {
                int err = HCNetSDKJNAInstance.getInstance().NET_DVR_GetLastError();
                return new OperationResult(false, t("登录 NVR 失败 (" + nvrDevice.getIp() + ", err=" + err + ")",
                        "NVR login failed (" + nvrDevice.getIp() + ", err=" + err + ")"));
            }
            log(t("[NVR] 已登录海康 NVR: " + nvrDevice.getIp() + " (userId=" + nvrUserId + ")",
                    "[NVR] Logged in Hikvision NVR: " + nvrDevice.getIp() + " (userId=" + nvrUserId + ")"));

            NET_DVR_IPPARACFG_V40 firstCfg = new NET_DVR_IPPARACFG_V40();
            if (!HCNetSDK.getInstance().NET_DVR_GetDVRConfig(nvrUserId, HCNetSDK.NET_DVR_GET_IPPARACFG_V40, 0, firstCfg)) {
                int err = HCNetSDK.getInstance().NET_DVR_GetLastError();
                return new OperationResult(false, t("读取 NVR IP 通道配置失败 (err=" + err + ")",
                        "Failed to read NVR IP channel config (err=" + err + ")"));
            }

            int groupNum = Math.max(1, firstCfg.dwGroupNum > 0 ? firstCfg.dwGroupNum : (firstCfg.dwDChanNum + 63) / 64);
            int totalDChan = firstCfg.dwDChanNum;
            int mountedCount = 0;
            int mountedDevCount = 0;
            StringBuilder report = new StringBuilder();
            int camIdx = 0;

            // Pre-probe channel counts for Hikvision IPCs (supports dual-lens / multi-channel cameras)
            int[] startChans = new int[cameras.size()];
            int[] chanCounts = new int[cameras.size()];
            for (int i = 0; i < cameras.size(); i++) {
                int[] chInfo = probeHikvisionCameraChannels(cameras.get(i), camUser, camPass);
                startChans[i] = chInfo[0];
                chanCounts[i] = chInfo[1];
            }

            int curOffset = 0;
            for (int g = 0; g < groupNum && camIdx < cameras.size(); g++) {
                NET_DVR_IPPARACFG_V40 cfg = (g == 0) ? firstCfg : new NET_DVR_IPPARACFG_V40();
                if (g > 0 && !HCNetSDK.getInstance().NET_DVR_GetDVRConfig(nvrUserId, HCNetSDK.NET_DVR_GET_IPPARACFG_V40, g, cfg)) {
                    continue;
                }
                if (cfg.struIPChanInfo == null || cfg.struIPDevInfo == null) {
                    continue;
                }

                // Collect active IPIDs in this group
                Set<Integer> usedIpIds = new HashSet<>();
                for (NET_DVR_IPCHANINFO ch : cfg.struIPChanInfo) {
                    if (ch != null && ch.byEnable == 1 && (ch.byIPID & 0xFF) > 0) {
                        usedIpIds.add(ch.byIPID & 0xFF);
                    }
                }

                boolean groupDirty = false;
                int curGroupIpId = -1;
                int curGroupCamIdx = -1;
                int maxSlots = Math.min(64, cfg.struIPChanInfo.length);
                for (int slot = 0; slot < maxSlots && camIdx < cameras.size(); slot++) {
                    int globalIdx = g * 64 + slot;
                    if (totalDChan > 0 && globalIdx >= totalDChan) break;

                    NET_DVR_IPCHANINFO ch = cfg.struIPChanInfo[slot];
                    if (ch == null || ch.byEnable != 0) continue;

                    DiscoveredCamera cam = cameras.get(camIdx);
                    if (curGroupCamIdx != camIdx || curGroupIpId <= 0) {
                        // Allocate one IPDevInfo slot per camera in this group and reuse it across all channels of the camera
                        int freeDevIdx = findFreeIpDevSlot(cfg.struIPDevInfo, usedIpIds);
                        if (freeDevIdx < 0) break;

                        NET_DVR_IPDEVINFO_V31 dev = cfg.struIPDevInfo[freeDevIdx];
                        dev.byEnable = 1;
                        dev.byProType = (byte) (cam.protocol == ProtocolType.ONVIF ? 5 : 0);
                        copyToCBytes(camUser, dev.sUserName);
                        copyToCBytes(camPass, dev.sPassword);
                        copyToCBytes(cam.ip, dev.struIP.sIpV4);
                        dev.wDVRPort = cam.port > 0 ? cam.port : (cam.protocol == ProtocolType.ONVIF ? 80 : 8000);

                        curGroupIpId = freeDevIdx + 1;
                        curGroupCamIdx = camIdx;
                        usedIpIds.add(curGroupIpId);
                    }

                    int remoteChNo = startChans[camIdx] + curOffset;
                    ch.byEnable = 1;
                    ch.byIPID = (byte) curGroupIpId;
                    ch.byChannel = (byte) remoteChNo;
                    groupDirty = true;

                    int dChanNo = firstCfg.dwStartDChan + globalIdx;
                    report.append("D").append(globalIdx + 1)
                            .append(" (ch").append(dChanNo).append(") <- ").append(cam.ip);
                    if (chanCounts[camIdx] > 1) {
                        report.append(" [ch").append(remoteChNo).append("]");
                    }
                    report.append("\n");
                    mountedCount++;

                    curOffset++;
                    if (curOffset >= chanCounts[camIdx]) {
                        mountedDevCount++;
                        camIdx++;
                        curOffset = 0;
                        curGroupIpId = -1;
                        curGroupCamIdx = -1;
                    }
                }

                if (groupDirty) {
                    boolean setOk = HCNetSDK.getInstance().NET_DVR_SetDVRConfig(nvrUserId, HCNetSDK.NET_DVR_SET_IPPARACFG_V40, g, cfg);
                    if (!setOk) {
                        int err = HCNetSDK.getInstance().NET_DVR_GetLastError();
                        log(t("[NVR] 写入组 " + g + " 失败 (err=" + err + ")", "[NVR] Write group " + g + " failed (err=" + err + ")"));
                        return new OperationResult(false, t("写入 NVR 通道配置失败 (err=" + err + "，若为 err=11 请检查 NVR 通道协议或固件限制)",
                                "Failed to write NVR config (err=" + err + ")"));
                    }
                    log(t("[NVR] 组 " + g + " 通道配置写入成功", "[NVR] Group " + g + " config written"));
                }
            }

            if (mountedCount == 0) {
                return new OperationResult(false, t("未找到空闲 NVR 通道槽位", "No free NVR channel slot found"));
            }
            if (curOffset > 0 && camIdx < cameras.size()) {
                mountedDevCount++;
            }
            return new OperationResult(true, t(
                    "成功挂载 " + mountedDevCount + " 台设备 / " + mountedCount + " 路通道到 NVR:\n" + report.toString().trim(),
                    "Mounted " + mountedDevCount + " device(s) / " + mountedCount + " channel(s) to NVR:\n" + report.toString().trim()));
        } finally {
            if (nvrUserId >= 0) {
                HCNetSDKJNAInstance.getInstance().NET_DVR_Logout(nvrUserId);
            }
            if (boundProcess && ethHelper != null) {
                ethHelper.bindProcessToEthernet(false);
            }
        }
    }

    /**
     * Probe a Hikvision camera's channel count (for dual-lens / multi-channel IPCs).
     * Returns {startChan, chanCount}; falls back to {1, 1} for ONVIF/unreachable devices.
     */
    private int[] probeHikvisionCameraChannels(DiscoveredCamera cam, String camUser, String camPass) {
        if (cam == null || cam.protocol != ProtocolType.HIKVISION) {
            return new int[]{1, 1};
        }
        int camUid = -1;
        try {
            HCNetSDK.getInstance().NET_DVR_Init();
            HCNetSDKByJNA.NET_DVR_USER_LOGIN_INFO loginInfo = new HCNetSDKByJNA.NET_DVR_USER_LOGIN_INFO();
            copyToCBytes(cam.ip, loginInfo.sDeviceAddress);
            copyToCBytes(camUser != null && !camUser.isEmpty() ? camUser : "admin", loginInfo.sUserName);
            copyToCBytes(camPass != null ? camPass : "", loginInfo.sPassword);
            loginInfo.wPort = (short) (cam.port > 0 ? cam.port : 8000);
            HCNetSDKByJNA.NET_DVR_DEVICEINFO_V40 devInfo = new HCNetSDKByJNA.NET_DVR_DEVICEINFO_V40();
            loginInfo.write();
            camUid = HCNetSDKJNAInstance.getInstance().NET_DVR_Login_V40(loginInfo.getPointer(), devInfo.getPointer());
            if (camUid < 0) {
                int err = HCNetSDKJNAInstance.getInstance().NET_DVR_GetLastError();
                log(t("[NVR] 探测相机通道数失败(" + cam.ip + ", err=" + err + ")，默认按 1 路挂载",
                        "[NVR] Failed to probe camera channels (" + cam.ip + ", err=" + err + "), defaulting to 1"));
                return new int[]{1, 1};
            }
            devInfo.read();
            int analogChans = devInfo.struDeviceV30.byChanNum & 0xFF;
            int startChan = (devInfo.struDeviceV30.byStartChan & 0xFF) > 0 ? (devInfo.struDeviceV30.byStartChan & 0xFF) : 1;
            int ipChans = (devInfo.struDeviceV30.byIPChanNum & 0xFF) + ((devInfo.struDeviceV30.byHighDChanNum & 0xFF) * 256);
            int count = analogChans >= 1 ? Math.min(analogChans, 16) : 1;
            log(t("[NVR] 探测相机 " + cam.ip + " 通道: byChanNum=" + analogChans
                            + " byStartChan=" + startChan + " ipChans=" + ipChans + " -> 挂载 " + count + " 路",
                    "[NVR] Probed " + cam.ip + " channels: byChanNum=" + analogChans
                            + " byStartChan=" + startChan + " ipChans=" + ipChans + " -> mounting " + count));
            return new int[]{startChan, count};
        } catch (Throwable t) {
            log(t("[NVR] 探测相机通道异常(" + cam.ip + "): " + t.getMessage(),
                    "[NVR] Probe camera channels error (" + cam.ip + "): " + t.getMessage()));
            return new int[]{1, 1};
        } finally {
            if (camUid >= 0) {
                try {
                    HCNetSDKJNAInstance.getInstance().NET_DVR_Logout(camUid);
                } catch (Throwable ignored) {}
            }
        }
    }

    private static int findFreeIpDevSlot(NET_DVR_IPDEVINFO_V31[] devs, Set<Integer> usedIpIds) {
        if (devs == null) return -1;
        for (int i = 0; i < devs.length; i++) {
            int ipId = i + 1;
            NET_DVR_IPDEVINFO_V31 d = devs[i];
            if (d == null) continue;
            String existingIp = d.struIP != null ? decodeCBytes(d.struIP.sIpV4) : "";
            boolean isZeroOrEmpty = existingIp.isEmpty() || "0.0.0.0".equals(existingIp);
            if (d.byEnable == 0 && (isZeroOrEmpty || !usedIpIds.contains(ipId))) {
                return i;
            }
        }
        return -1;
    }

    private byte[] exchangeSadpCode(EthernetNetworkHelper ethHelper, String mac, KeyPair keyPair) {
        String pubB64 = SadpCryptoHelper.encodeRsaPublicKeyPkcs1Base64(keyPair.getPublic().getEncoded());
        String uuid = UUID.randomUUID().toString().toUpperCase(Locale.US);
        String xml = "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                + "<Probe><Uuid>" + uuid + "</Uuid>"
                + "<MAC>" + escXml(mac) + "</MAC>"
                + "<Types>exchangecode</Types>"
                + "<Code>" + escXml(pubB64) + "</Code>"
                + "</Probe>";
        String resp = sendSadpCommand(ethHelper, xml, uuid, 3500);
        if (resp == null) {
            log(t("[SADP] exchangecode 超时未收到设备响应 (UDP 37020)", "[SADP] exchangecode timeout (UDP 37020)"));
            return null;
        }
        if (!isSadpSuccess(resp)) {
            log(t("[SADP] exchangecode 被设备拒绝: " + summarizeXmlResult(resp), "[SADP] exchangecode rejected: " + summarizeXmlResult(resp)));
            return null;
        }
        String codeB64 = extractXmlTag(resp, "Code");
        if (codeB64.isEmpty()) {
            return null;
        }
        try {
            byte[] szRandom = SadpCryptoHelper.decryptExchangeCode(keyPair.getPrivate(), codeB64);
            log(t("[SADP] exchangecode 密钥交换成功 (key_len=" + szRandom.length + ")",
                    "[SADP] exchangecode key exchange OK (key_len=" + szRandom.length + ")"));
            return szRandom;
        } catch (Throwable t) {
            log(t("[SADP] exchangecode RSA 解密失败: " + t.getMessage(), "[SADP] exchangecode RSA decrypt failed: " + t.getMessage()));
            return null;
        }
    }

    private String buildSadpUpdateXml(
            String uuid,
            DiscoveredCamera cam,
            String encodedPassword,
            String newIp,
            String mask,
            String gw,
            boolean includePwErrorParse
    ) {
        return "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                + "<Probe><Uuid>" + uuid + "</Uuid>"
                + "<Types>update</Types>"
                + (includePwErrorParse ? "<PWErrorParse>true</PWErrorParse>" : "")
                + "<MAC>" + escXml(cam.mac) + "</MAC>"
                + "<Password>" + escXml(encodedPassword) + "</Password>"
                + "<IPv4Address>" + escXml(newIp) + "</IPv4Address>"
                + "<CommandPort>" + (cam.port > 0 ? cam.port : 8000) + "</CommandPort>"
                + "<IPv4SubnetMask>" + escXml(mask) + "</IPv4SubnetMask>"
                + "<IPv4Gateway>" + escXml(gw) + "</IPv4Gateway>"
                + "<IPv6Address>" + escXml(cam.ipv6Address) + "</IPv6Address>"
                + "<IPv6Gateway>" + escXml(cam.ipv6Gateway) + "</IPv6Gateway>"
                + "<IPv6MaskLen>" + escXml(cam.ipv6MaskLen) + "</IPv6MaskLen>"
                + "<DHCP>false</DHCP>"
                + "<HttpPort>" + (cam.httpPort > 0 ? cam.httpPort : 80) + "</HttpPort>"
                + "</Probe>";
    }

    /**
     * Send a single SADP UDP multicast packet to 239.255.255.250:37020 (no duplicate broadcast)
     * and wait for a ProbeMatch whose &lt;Uuid&gt; matches {@code expectedUuid}.
     */
    private String sendSadpCommand(EthernetNetworkHelper ethHelper, String xml, String expectedUuid, int timeoutMs) {
        MulticastSocket rxSocket = null;
        MulticastSocket txSocket = null;
        try {
            rxSocket = createSadpMulticastRxSocket(ethHelper, 200);
            txSocket = createBoundMulticastSocket(ethHelper, 120);
            byte[] data = xml.getBytes(StandardCharsets.UTF_8);
            txSocket.send(new DatagramPacket(data, data.length, InetAddress.getByName(SADP_MULTICAST_IP), SADP_PORT));

            long deadline = System.currentTimeMillis() + timeoutMs;
            byte[] buf = new byte[8192];
            while (System.currentTimeMillis() < deadline) {
                for (MulticastSocket sock : new MulticastSocket[]{rxSocket, txSocket}) {
                    if (sock == null) continue;
                    try {
                        DatagramPacket resp = new DatagramPacket(buf, buf.length);
                        sock.receive(resp);
                        String respXml = new String(resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8);
                        if (!respXml.contains("<ProbeMatch")) {
                            // Ignore our own multicast loopback <Probe> packet
                            continue;
                        }
                        String respUuid = extractXmlTag(respXml, "Uuid");
                        if (expectedUuid == null || expectedUuid.isEmpty()
                                || respUuid.isEmpty() || expectedUuid.equalsIgnoreCase(respUuid)) {
                            return respXml;
                        }
                    } catch (SocketTimeoutException ignored) {
                    }
                }
            }
            return null;
        } catch (Throwable t) {
            AppLogger.d(MODULE, "sendSadpCommand err=" + t.getMessage());
            return null;
        } finally {
            closeQuietly(rxSocket);
            closeQuietly(txSocket);
        }
    }

    /**
     * Create a MulticastSocket bound to UDP 37020 and joined to 239.255.255.250
     * so multicast ProbeMatch replies from unactivated/cross-subnet cameras are received.
     */
    private MulticastSocket createSadpMulticastRxSocket(EthernetNetworkHelper ethHelper, int soTimeoutMs) {
        try {
            MulticastSocket rx = new MulticastSocket(null);
            rx.setReuseAddress(true);
            rx.bind(new InetSocketAddress(SADP_PORT));
            rx.setSoTimeout(soTimeoutMs);
            InetAddress group = InetAddress.getByName(SADP_MULTICAST_IP);
            if (ethHelper != null) {
                try {
                    ethHelper.bindSocket(rx);
                } catch (Throwable ignored) {
                }
                NetworkInterface nic = ethHelper.getEthernetNetworkInterface();
                if (nic != null) {
                    try {
                        rx.joinGroup(new InetSocketAddress(group, SADP_PORT), nic);
                        return rx;
                    } catch (Throwable ignored) {
                    }
                }
            }
            try {
                rx.joinGroup(group);
            } catch (Throwable ignored) {
            }
            return rx;
        } catch (Throwable t) {
            AppLogger.d(MODULE, "createSadpMulticastRxSocket err=" + t.getMessage());
            return null;
        }
    }

    private MulticastSocket createBoundMulticastSocket(EthernetNetworkHelper ethHelper, int soTimeoutMs) throws Exception {
        MulticastSocket socket = new MulticastSocket(null);
        socket.setReuseAddress(true);
        socket.bind(new InetSocketAddress(0));
        socket.setTimeToLive(4);
        socket.setSoTimeout(soTimeoutMs);
        if (ethHelper != null) {
            ethHelper.bindSocket(socket);
            NetworkInterface nic = ethHelper.getEthernetNetworkInterface();
            if (nic != null) {
                try {
                    socket.setNetworkInterface(nic);
                } catch (Throwable ignored) {
                }
            }
        }
        return socket;
    }

    private int loginHikvision(String ip, int port, String user, String pass) {
        try {
            HCNetSDK.getInstance().NET_DVR_Init();
            HCNetSDKByJNA.NET_DVR_USER_LOGIN_INFO loginInfo = new HCNetSDKByJNA.NET_DVR_USER_LOGIN_INFO();
            copyToCBytes(ip, loginInfo.sDeviceAddress);
            copyToCBytes(user != null ? user : "admin", loginInfo.sUserName);
            copyToCBytes(pass != null ? pass : "", loginInfo.sPassword);
            loginInfo.wPort = (short) port;
            HCNetSDKByJNA.NET_DVR_DEVICEINFO_V40 devInfo = new HCNetSDKByJNA.NET_DVR_DEVICEINFO_V40();
            loginInfo.write();
            return HCNetSDKJNAInstance.getInstance().NET_DVR_Login_V40(loginInfo.getPointer(), devInfo.getPointer());
        } catch (Throwable t) {
            log(t("[HCNetSDK] 登录异常: " + t.getMessage(), "[HCNetSDK] Login error: " + t.getMessage()));
            return -1;
        }
    }

    private OperationResult modifyIpViaIsapi(
            EthernetNetworkHelper ethHelper,
            DiscoveredCamera cam,
            String newIp,
            String mask,
            String gw,
            String user,
            String pass
    ) {
        String body = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                + "<IPAddress xmlns=\"http://www.hikvision.com/ver20/XMLSchema\">"
                + "<ipVersion>v4</ipVersion>"
                + "<addressingType>static</addressingType>"
                + "<ipAddress>" + escXml(newIp) + "</ipAddress>"
                + "<subnetMask>" + escXml(mask) + "</subnetMask>"
                + (gw.isEmpty() ? "" : "<DefaultGateway><ipAddress>" + escXml(gw) + "</ipAddress></DefaultGateway>")
                + "</IPAddress>";
        OperationResult res = isapiPut(ethHelper, cam.ip, cam.httpPort > 0 ? cam.httpPort : 80,
                "/ISAPI/System/Network/interfaces/1/ipAddress", body, user, pass);
        if (res.success) {
            log(t("[ISAPI] 改 IP 成功: " + newIp, "[ISAPI] IP updated: " + newIp));
            return new OperationResult(true, t("ISAPI 改 IP 成功: " + newIp, "ISAPI IP updated: " + newIp));
        }
        return res;
    }

    private OperationResult factoryResetDahua(EthernetNetworkHelper ethHelper, DiscoveredCamera cam, String pwd) {
        int sdkPort = cam.port > 0 ? cam.port : 37777;
        int httpPort = cam.httpPort > 0 ? cam.httpPort : 80;
        log(t("[Dahua] 开始恢复出厂: ip=" + cam.ip + " port=" + sdkPort + " http=" + httpPort + " mac=" + cam.mac,
                "[Dahua] Starting factory reset: ip=" + cam.ip + " port=" + sdkPort + " http=" + httpPort + " mac=" + cam.mac));

        if (ensureDahuaSdk()) {
            NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY stuIn = new NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY();
            copyToCBytes(cam.ip, stuIn.szIP);
            stuIn.nPort = sdkPort;
            copyToCBytes("admin", stuIn.szUserName);
            copyToCBytes(pwd, stuIn.szPassword);
            stuIn.emSpecCap = EM_LOGIN_SPAC_CAP_TYPE.EM_LOGIN_SPEC_CAP_TCP;
            NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY stuOut = new NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY();

            long loginHandle = 0;
            for (int attempt = 1; attempt <= 2; attempt++) {
                loginHandle = INetSDK.LoginWithHighLevelSecurity(stuIn, stuOut);
                int lErr = loginHandle == 0 ? INetSDK.GetLastError() : 0;
                log("[Dahua] Login attempt=" + attempt + " handle=" + loginHandle + " err=" + lErr);
                if (loginHandle != 0) break;
                try {
                    Thread.sleep(400);
                } catch (InterruptedException ignored) {}
            }

            if (loginHandle != 0) {
                try {
                    boolean ok = INetSDK.ControlDevice(
                            loginHandle,
                            CtrlType.SDK_CTRL_RESTOREDEFAULT,
                            Integer.valueOf(0x80000000),
                            10000
                    );
                    int err = INetSDK.GetLastError();
                    log("[Dahua] ControlDevice(RESTOREDEFAULT, 0x80000000) ok=" + ok + " err=" + err);

                    if (!ok) {
                        NET_CTRL_RESTORE_DEFAULT exParam = new NET_CTRL_RESTORE_DEFAULT();
                        exParam.szCfgNames = "All";
                        ok = INetSDK.ControlDevice(
                                loginHandle,
                                CtrlType.SDK_CTRL_RESTOREDEFAULT_EX,
                                exParam,
                                10000
                        );
                        err = INetSDK.GetLastError();
                        log("[Dahua] ControlDevice(RESTOREDEFAULT_EX) ok=" + ok + " err=" + err);
                    }

                    INetSDK.Logout(loginHandle);
                    loginHandle = 0;

                    if (ok) {
                        try {
                            Thread.sleep(1200);
                        } catch (InterruptedException ignored) {}
                        boolean stillAlive = isTcpReachable(ethHelper, cam.ip, sdkPort, 1500);
                        log("[Dahua] 首次指令后端口存活探测 stillAlive=" + stillAlive);
                        if (stillAlive) {
                            long loginHandle2 = INetSDK.LoginWithHighLevelSecurity(stuIn, stuOut);
                            log("[Dahua] 二次确认登录 handle=" + loginHandle2);
                            if (loginHandle2 != 0) {
                                try {
                                    boolean ok2 = INetSDK.ControlDevice(
                                            loginHandle2,
                                            CtrlType.SDK_CTRL_RESTOREDEFAULT,
                                            Integer.valueOf(0x80000000),
                                            10000
                                    );
                                    int err2 = INetSDK.GetLastError();
                                    log("[Dahua] 二次 ControlDevice(RESTOREDEFAULT) ok=" + ok2 + " err=" + err2);
                                } finally {
                                    INetSDK.Logout(loginHandle2);
                                }
                            }
                        }
                        return new OperationResult(
                                true,
                                t("已通过大华 NetSDK 下发恢复出厂指令 (" + cam.ip + ")，设备重启后将恢复默认 IP (192.168.1.108)。"
                                        + "注：大华/乐橙部分固件远程恢复默认会保留原密码与激活状态，如需清除密码请使用机身复位键。",
                                        "Dahua NetSDK factory reset sent (" + cam.ip + "). Device will reboot to default IP 192.168.1.108.")
                        );
                    }
                } finally {
                    if (loginHandle != 0) {
                        try {
                            INetSDK.Logout(loginHandle);
                        } catch (Throwable ignored) {}
                    }
                }
            }
        }

        String[] cgiPaths = new String[]{
                "/cgi-bin/magicBox.cgi?action=resetSystemEx&type=all",
                "/cgi-bin/magicBox.cgi?action=resetSystem"
        };
        String lastErr = "";
        for (String path : cgiPaths) {
            OperationResult cgiRes = httpDigestRequest(ethHelper, cam.ip, httpPort, "GET", path, null, "admin", pwd);
            log("[Dahua CGI " + path + "] ok=" + cgiRes.success + " msg=" + cgiRes.message);
            if (cgiRes.success) {
                return new OperationResult(true, t("已向 " + cam.ip + " 下发大华/乐橙恢复出厂指令，请等待 1~2 分钟设备重启后重新扫描",
                        "Factory reset sent to " + cam.ip + ". Wait 1-2 min for reboot and rescan."));
            }
            lastErr = cgiRes.message;
        }
        return new OperationResult(false, t("大华/乐橙恢复出厂失败（请确保设备已改到同网段且密码正确）: " + lastErr,
                "Dahua/Imou factory reset failed (check subnet & password): " + lastErr));
    }

    private boolean isTcpReachable(EthernetNetworkHelper ethHelper, String ip, int port, int timeoutMs) {
        try (java.net.Socket s = (ethHelper != null && ethHelper.getEthernetNetwork() != null)
                ? ethHelper.getEthernetNetwork().getSocketFactory().createSocket()
                : new java.net.Socket()) {
            s.connect(new InetSocketAddress(ip, port), timeoutMs);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private OperationResult isapiPut(
            EthernetNetworkHelper ethHelper,
            String ip,
            int httpPort,
            String path,
            String body,
            String user,
            String pass
    ) {
        return httpDigestRequest(ethHelper, ip, httpPort, "PUT", path, body, user, pass);
    }

    private OperationResult httpDigestRequest(
            EthernetNetworkHelper ethHelper,
            String ip,
            int httpPort,
            String method,
            String path,
            String body,
            String user,
            String pass
    ) {
        try {
            URL url = new URL("http://" + ip + ":" + httpPort + path);
            String basicAuth = "Basic " + SadpCryptoHelper.base64Encode((user + ":" + pass).getBytes(StandardCharsets.UTF_8));
            HttpURLConnection conn = openIsapiConnection(ethHelper, url);
            try {
                conn.setRequestMethod(method);
                conn.setConnectTimeout(3000);
                conn.setReadTimeout(4000);
                conn.setRequestProperty("Authorization", basicAuth);
                if (body != null) {
                    conn.setDoOutput(true);
                    conn.setRequestProperty("Content-Type", "application/xml");
                    try (OutputStream os = conn.getOutputStream()) {
                        os.write(body.getBytes(StandardCharsets.UTF_8));
                    }
                }
                int code = conn.getResponseCode();
                if (code >= 200 && code < 300) {
                    String respTxt = readHttpBody(conn);
                    if ("GET".equals(method) && !respTxt.toUpperCase(Locale.US).contains("OK")) {
                        return new OperationResult(false, "HTTP " + code + " (" + respTxt + ")");
                    }
                    return new OperationResult(true, "HTTP " + code);
                }
                if (code == 401) {
                    String wwwAuth = conn.getHeaderField("WWW-Authenticate");
                    if (wwwAuth != null && wwwAuth.toLowerCase(Locale.US).contains("digest")) {
                        conn.disconnect();
                        String digestAuth = SadpCryptoHelper.buildDigestAuthHeader(wwwAuth, method, path, user, pass);
                        if (digestAuth != null) {
                            HttpURLConnection conn2 = openIsapiConnection(ethHelper, url);
                            try {
                                conn2.setRequestMethod(method);
                                conn2.setConnectTimeout(3000);
                                conn2.setReadTimeout(4000);
                                conn2.setRequestProperty("Authorization", digestAuth);
                                if (body != null) {
                                    conn2.setDoOutput(true);
                                    conn2.setRequestProperty("Content-Type", "application/xml");
                                    try (OutputStream os2 = conn2.getOutputStream()) {
                                        os2.write(body.getBytes(StandardCharsets.UTF_8));
                                    }
                                }
                                int code2 = conn2.getResponseCode();
                                if (code2 >= 200 && code2 < 300) {
                                    String respTxt2 = readHttpBody(conn2);
                                    if ("GET".equals(method) && !respTxt2.toUpperCase(Locale.US).contains("OK")) {
                                        return new OperationResult(false, "HTTP " + code2 + " (" + respTxt2 + ")");
                                    }
                                    return new OperationResult(true, "HTTP " + code2);
                                }
                                return new OperationResult(false, "HTTP " + code2);
                            } finally {
                                conn2.disconnect();
                            }
                        }
                    }
                }
                return new OperationResult(false, "HTTP " + code);
            } finally {
                conn.disconnect();
            }
        } catch (Throwable t) {
            return new OperationResult(false, t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
        }
    }

    private String readHttpBody(HttpURLConnection conn) {
        try (InputStream is = conn.getInputStream()) {
            if (is == null) return "";
            byte[] buf = new byte[1024];
            int n = is.read(buf);
            return n > 0 ? new String(buf, 0, n, StandardCharsets.UTF_8).trim() : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    private HttpURLConnection openIsapiConnection(EthernetNetworkHelper ethHelper, URL url) throws Exception {
        if (ethHelper != null && ethHelper.getEthernetNetwork() != null) {
            return (HttpURLConnection) ethHelper.getEthernetNetwork().openConnection(url);
        }
        return (HttpURLConnection) url.openConnection();
    }

    private static boolean isSadpSuccess(String resp) {
        return resp != null && resp.contains("<Result>success</Result>");
    }

    private String summarizeXmlResult(String resp) {
        if (resp == null) return t("无响应", "No response");
        String r = extractXmlTag(resp, "Result");
        return r.isEmpty() ? t("未知响应", "Unknown response") : ("Result=" + r);
    }

    public static DiscoveredCamera parseHikvisionSadpXml(String xml) {
        if (xml == null || (!xml.contains("<ProbeMatch>") && !xml.contains("<MAC>") && !xml.contains("<IPv4Address>"))) {
            return null;
        }
        DiscoveredCamera cam = new DiscoveredCamera();
        cam.protocol = ProtocolType.HIKVISION;
        cam.discoverySource = "SADP";
        cam.mac = extractXmlTag(xml, "MAC");
        cam.serialNumber = extractXmlTag(xml, "DeviceSN");
        cam.model = extractXmlTag(xml, "DeviceDescription");
        cam.firmware = extractXmlTag(xml, "SoftwareVersion");
        cam.ip = extractXmlTag(xml, "IPv4Address");
        cam.subnetMask = extractXmlTag(xml, "IPv4SubnetMask");
        if (cam.subnetMask.isEmpty()) cam.subnetMask = "255.255.255.0";
        cam.gateway = extractXmlTag(xml, "IPv4Gateway");
        cam.ipv6Address = extractXmlTag(xml, "IPv6Address");
        cam.ipv6Gateway = extractXmlTag(xml, "IPv6Gateway");
        cam.ipv6MaskLen = extractXmlTag(xml, "IPv6MaskLen");
        String cmdPort = extractXmlTag(xml, "CommandPort");
        cam.port = parseIntOrDefault(cmdPort, 8000);
        String httpPort = extractXmlTag(xml, "HttpPort");
        cam.httpPort = parseIntOrDefault(httpPort, 80);
        String act = extractXmlTag(xml, "Activated");
        if (!act.isEmpty()) {
            cam.activated = "true".equalsIgnoreCase(act) || "1".equals(act);
        }
        String dhcp = extractXmlTag(xml, "DHCP");
        cam.dhcpEnabled = "true".equalsIgnoreCase(dhcp) || "1".equals(dhcp);
        if (cam.ip.isEmpty() && cam.mac.isEmpty()) {
            return null;
        }
        return cam;
    }

    public static DiscoveredCamera parseOnvifProbeMatchXml(String xml) {
        if (xml == null || !xml.contains("XAddrs")) {
            return null;
        }
        String xaddrs = extractXmlTagNS(xml, "XAddrs");
        if (xaddrs.isEmpty()) return null;
        String firstUrl = xaddrs.trim().split("\\s+")[0];

        DiscoveredCamera cam = new DiscoveredCamera();
        cam.protocol = ProtocolType.ONVIF;
        cam.discoverySource = "ONVIF";
        cam.onvifXAddr = firstUrl;
        cam.activated = true;

        Matcher m = Pattern.compile("https?://([^/:]+)(?::(\\d+))?").matcher(firstUrl);
        if (m.find()) {
            cam.ip = m.group(1);
            cam.httpPort = m.group(2) != null ? parseIntOrDefault(m.group(2), 80) : 80;
            cam.port = cam.httpPort;
        }
        String scopes = extractXmlTagNS(xml, "Scopes");
        Matcher nm = Pattern.compile("onvif://www\\.onvif\\.org/name/([^\\s<]+)").matcher(scopes);
        if (nm.find()) {
            cam.model = nm.group(1).replace("%20", " ");
        } else {
            cam.model = "ONVIF";
        }
        if (cam.ip.isEmpty()) return null;
        return cam;
    }

    private static String extractXmlTag(String xml, String tag) {
        Matcher m = Pattern.compile("<" + tag + ">([^<]*)</" + tag + ">", Pattern.CASE_INSENSITIVE).matcher(xml);
        return m.find() ? m.group(1).trim() : "";
    }

    private static String extractXmlTagNS(String xml, String localTag) {
        Matcher m = Pattern.compile("<(?:[a-zA-Z0-9_]+:)?" + localTag + ">([^<]*)</(?:[a-zA-Z0-9_]+:)?" + localTag + ">",
                Pattern.CASE_INSENSITIVE).matcher(xml);
        return m.find() ? m.group(1).trim() : "";
    }

    private static int parseIntOrDefault(String raw, int def) {
        try {
            return raw == null || raw.isEmpty() ? def : Integer.parseInt(raw.trim());
        } catch (NumberFormatException e) {
            return def;
        }
    }

    private static String escXml(String s) {
        if (s == null) return "";
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }

    private static String decodeCBytes(byte[] raw) {
        if (raw == null) return "";
        int len = 0;
        while (len < raw.length && raw[len] != 0) len++;
        return new String(raw, 0, len, StandardCharsets.UTF_8).trim();
    }

    private static void copyToCBytes(String src, byte[] dst) {
        if (dst == null || src == null) return;
        byte[] b = src.getBytes(StandardCharsets.UTF_8);
        int n = Math.min(b.length, Math.max(0, dst.length - 1));
        Arrays.fill(dst, (byte) 0);
        System.arraycopy(b, 0, dst, 0, n);
    }

    private static void closeQuietly(MulticastSocket socket) {
        if (socket != null) {
            try {
                socket.close();
            } catch (Throwable ignored) {
            }
        }
    }

    private static WifiManager.MulticastLock acquireMulticastLock(Context context) {
        if (context == null) return null;
        try {
            WifiManager wm = (WifiManager) context.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                WifiManager.MulticastLock lock = wm.createMulticastLock("WeViewCamLanDiscovery");
                lock.setReferenceCounted(false);
                lock.acquire();
                return lock;
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static void releaseMulticastLock(WifiManager.MulticastLock lock) {
        if (lock != null) {
            try {
                if (lock.isHeld()) lock.release();
            } catch (Throwable ignored) {
            }
        }
    }

    public static class CompleteRestoreInfo extends Structure {
        public int dwSize;
        public int dwChannel;
        public byte[] byRes = new byte[64];

        @Override
        protected List<String> getFieldOrder() {
            return Arrays.asList("dwSize", "dwChannel", "byRes");
        }
    }
}
