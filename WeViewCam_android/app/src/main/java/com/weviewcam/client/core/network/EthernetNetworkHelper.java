package com.weviewcam.client.core.network;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.NonNull;

import com.weviewcam.client.R;

import java.io.IOException;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.util.Enumeration;

/**
 * Monitors Type-C USB Ethernet adapters via ConnectivityManager (TRANSPORT_ETHERNET)
 * and binds discovery/config sockets directly to the wired interface to bypass 4G/Wi-Fi routing.
 */
public class EthernetNetworkHelper {

    public interface StatusListener {
        void onEthernetStatusChanged(boolean connected, String interfaceName, String ipv4);
    }

    private final Context context;
    private final ConnectivityManager cm;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private volatile Network ethernetNetwork;
    private volatile String interfaceName = "";
    private volatile String localIpv4 = "";
    private StatusListener listener;
    private ConnectivityManager.NetworkCallback networkCallback;

    public EthernetNetworkHelper(Context context) {
        this.context = context.getApplicationContext();
        this.cm = (ConnectivityManager) this.context.getSystemService(Context.CONNECTIVITY_SERVICE);
        refreshCurrentEthernet();
    }

    public void startMonitoring(StatusListener listener) {
        this.listener = listener;
        refreshCurrentEthernet();
        notifyListener();

        if (cm == null || networkCallback != null) {
            return;
        }
        NetworkRequest req = new NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_ETHERNET)
                .build();
        networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(@NonNull Network network) {
                ethernetNetwork = network;
                updateLinkInfo(network);
                notifyListener();
            }

            @Override
            public void onLinkPropertiesChanged(@NonNull Network network, @NonNull LinkProperties linkProperties) {
                ethernetNetwork = network;
                extractLinkProperties(linkProperties);
                notifyListener();
            }

            @Override
            public void onLost(@NonNull Network network) {
                if (network.equals(ethernetNetwork)) {
                    ethernetNetwork = null;
                    interfaceName = "";
                    localIpv4 = "";
                    refreshCurrentEthernet();
                    notifyListener();
                }
            }
        };
        try {
            cm.registerNetworkCallback(req, networkCallback);
        } catch (Throwable ignored) {
        }
    }

    public void stopMonitoring() {
        if (cm != null && networkCallback != null) {
            try {
                cm.unregisterNetworkCallback(networkCallback);
            } catch (Throwable ignored) {
            }
            networkCallback = null;
        }
        listener = null;
    }

    public void refreshCurrentEthernet() {
        if (cm != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            try {
                for (Network net : cm.getAllNetworks()) {
                    NetworkCapabilities caps = cm.getNetworkCapabilities(net);
                    if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) {
                        ethernetNetwork = net;
                        updateLinkInfo(net);
                        return;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
        // Fallback: inspect OS network interfaces for eth* / usb* / enx*
        NetworkInterface nic = findEthernetNetworkInterface();
        if (nic != null) {
            interfaceName = nic.getName();
            localIpv4 = extractIpv4FromNic(nic);
        }
    }

    private void updateLinkInfo(Network network) {
        if (cm == null || network == null) return;
        try {
            LinkProperties lp = cm.getLinkProperties(network);
            if (lp != null) {
                extractLinkProperties(lp);
            }
        } catch (Throwable ignored) {
        }
    }

    private void extractLinkProperties(LinkProperties lp) {
        if (lp == null) return;
        if (lp.getInterfaceName() != null) {
            interfaceName = lp.getInterfaceName();
        }
        String ip = "";
        for (LinkAddress la : lp.getLinkAddresses()) {
            InetAddress addr = la.getAddress();
            if (addr instanceof Inet4Address && !addr.isLoopbackAddress()) {
                ip = addr.getHostAddress();
                break;
            }
        }
        if (ip.isEmpty() && !interfaceName.isEmpty()) {
            try {
                NetworkInterface nic = NetworkInterface.getByName(interfaceName);
                if (nic != null) ip = extractIpv4FromNic(nic);
            } catch (Throwable ignored) {
            }
        }
        localIpv4 = ip != null ? ip : "";
    }

    private void notifyListener() {
        StatusListener l = listener;
        if (l == null) return;
        boolean connected = isEthernetConnected();
        String ifName = interfaceName;
        String ip = localIpv4;
        mainHandler.post(() -> l.onEthernetStatusChanged(connected, ifName, ip));
    }

    public boolean isEthernetConnected() {
        return ethernetNetwork != null || !interfaceName.isEmpty();
    }

    public Network getEthernetNetwork() {
        return ethernetNetwork;
    }

    public String getInterfaceName() {
        return interfaceName;
    }

    public String getLocalIpv4() {
        return localIpv4;
    }

    public String getFormattedStatus() {
        if (isEthernetConnected()) {
            String ifDisplay = !interfaceName.isEmpty() ? interfaceName : "USB-Ethernet";
            String ipDisplay = !localIpv4.isEmpty() ? localIpv4 : context.getString(R.string.eth_no_dhcp_suffix);
            return context.getString(R.string.eth_connected_fmt, ifDisplay, ipDisplay);
        }
        return context.getString(R.string.eth_not_detected);
    }

    public NetworkInterface getEthernetNetworkInterface() {
        if (!interfaceName.isEmpty()) {
            try {
                NetworkInterface nic = NetworkInterface.getByName(interfaceName);
                if (nic != null && nic.isUp()) return nic;
            } catch (Throwable ignored) {
            }
        }
        return findEthernetNetworkInterface();
    }

    public void bindSocket(DatagramSocket socket) throws IOException {
        if (socket == null) return;
        Network net = ethernetNetwork;
        if (net != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP_MR1) {
            net.bindSocket(socket);
        }
    }

    public void bindSocket(Socket socket) throws IOException {
        if (socket == null) return;
        Network net = ethernetNetwork;
        if (net != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            net.bindSocket(socket);
        }
    }

    public boolean bindProcessToEthernet(boolean enable) {
        if (cm == null) return false;
        Network target = enable ? ethernetNetwork : null;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                return cm.bindProcessToNetwork(target);
            } else {
                return ConnectivityManager.setProcessDefaultNetwork(target);
            }
        } catch (Throwable t) {
            return false;
        }
    }

    private static NetworkInterface findEthernetNetworkInterface() {
        try {
            Enumeration<NetworkInterface> nics = NetworkInterface.getNetworkInterfaces();
            while (nics != null && nics.hasMoreElements()) {
                NetworkInterface nic = nics.nextElement();
                if (!nic.isUp() || nic.isLoopback()) continue;
                String name = nic.getName() != null ? nic.getName().toLowerCase() : "";
                if (name.startsWith("eth") || name.startsWith("usb") || name.startsWith("enx")) {
                    return nic;
                }
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static String extractIpv4FromNic(NetworkInterface nic) {
        try {
            Enumeration<InetAddress> addrs = nic.getInetAddresses();
            while (addrs != null && addrs.hasMoreElements()) {
                InetAddress a = addrs.nextElement();
                if (a instanceof Inet4Address && !a.isLoopbackAddress()) {
                    return a.getHostAddress();
                }
            }
        } catch (Throwable ignored) {
        }
        return "";
    }
}
