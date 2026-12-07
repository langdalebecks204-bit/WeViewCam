package com.weviewcam.client.core.discovery;

import com.weviewcam.client.core.model.ProtocolType;

/**
 * Represents a camera/NVR discovered over Type-C wired Ethernet or LAN (SADP / Dahua / ONVIF).
 */
public class DiscoveredCamera {
    public ProtocolType protocol = ProtocolType.HIKVISION;
    public String mac = "";
    public String serialNumber = "";
    public String model = "";
    public String firmware = "";
    public String ip = "";
    public int port = 8000;
    public int httpPort = 80;
    public String subnetMask = "255.255.255.0";
    public String gateway = "";
    public String ipv6Address = "";
    public String ipv6Gateway = "";
    public String ipv6MaskLen = "";
    public boolean activated = true;
    public boolean dhcpEnabled = false;
    public String onvifXAddr = "";
    public String discoverySource = ""; // SADP / DAHUA / ONVIF
    public transient Object rawHandle;

    public String getUniqueKey() {
        if (mac != null && !mac.isEmpty()) {
            return mac.trim().toUpperCase().replace("-", ":");
        }
        if (serialNumber != null && !serialNumber.isEmpty()) {
            return serialNumber.trim();
        }
        return protocol.name() + ":" + ip + ":" + port;
    }
}
