package com.weviewcam.client;

import com.weviewcam.client.core.discovery.DiscoveredCamera;
import com.weviewcam.client.core.discovery.LanDeviceDiscoveryManager;

import org.junit.Test;

import static org.junit.Assert.*;

public class LanDiscoveryUnitTest {

    @Test
    public void testSadpAndOnvifXmlParsing() {
        String sadpXml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                + "<ProbeMatch><Uuid>1234</Uuid><DeviceSN>DS-2CD3T46WDV3-I320240101AAWR12345678</DeviceSN>"
                + "<MAC>44-19-B6-AA-BB-CC</MAC><IPv4Address>192.168.1.64</IPv4Address>"
                + "<IPv4SubnetMask>255.255.255.0</IPv4SubnetMask><IPv4Gateway>192.168.1.1</IPv4Gateway>"
                + "<CommandPort>8000</CommandPort><HttpPort>80</HttpPort>"
                + "<DeviceDescription>DS-2CD3T46WDV3-I3</DeviceDescription>"
                + "<Activated>false</Activated></ProbeMatch>";
        DiscoveredCamera hik = LanDeviceDiscoveryManager.parseHikvisionSadpXml(sadpXml);
        assertNotNull(hik);
        assertEquals("192.168.1.64", hik.ip);
        assertEquals(8000, hik.port);
        assertEquals("44-19-B6-AA-BB-CC", hik.mac);
        assertFalse(hik.activated);

        String onvifXml = "<e:Envelope><e:Body><d:ProbeMatches><d:ProbeMatch>"
                + "<d:Scopes>onvif://www.onvif.org/name/IPC-HDW2431T</d:Scopes>"
                + "<d:XAddrs>http://192.168.1.108:80/onvif/device_service</d:XAddrs>"
                + "</d:ProbeMatch></d:ProbeMatches></e:Body></e:Envelope>";
        DiscoveredCamera onvif = LanDeviceDiscoveryManager.parseOnvifProbeMatchXml(onvifXml);
        assertNotNull(onvif);
        assertEquals("192.168.1.108", onvif.ip);
        assertEquals(80, onvif.port);
        assertEquals("IPC-HDW2431T", onvif.model);
    }
}
