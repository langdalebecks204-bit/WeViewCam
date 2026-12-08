package com.weviewcam.client.ui.discovery;

import android.app.AlertDialog;
import android.app.Dialog;
import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.weviewcam.client.R;
import com.weviewcam.client.core.discovery.DiscoveredCamera;
import com.weviewcam.client.core.discovery.LanDeviceDiscoveryManager;
import com.weviewcam.client.core.manager.DeviceManager;
import com.weviewcam.client.core.model.DeviceInfo;
import com.weviewcam.client.core.model.ProtocolType;
import com.weviewcam.client.core.network.EthernetNetworkHelper;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Dialog for Type-C USB Ethernet direct camera discovery, encrypted activation,
 * single/batch IP modification, factory reset, NVR mounting, and import into DeviceManager.
 */
public class LanDiscoveryDialog extends Dialog {

    public interface OnDeviceImportedListener {
        void onDeviceImported();
    }

    private final OnDeviceImportedListener importedListener;
    private final EthernetNetworkHelper ethHelper;
    private final LanDeviceDiscoveryManager discoveryManager = new LanDeviceDiscoveryManager();
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private TextView tvEthStatus;
    private CheckBox chkBindEth;
    private CheckBox chkSelectAll;
    private Button btnScan;
    private Button btnBatchIp;
    private Button btnMountNvr;
    private ProgressBar pbScanning;
    private TextView tvScanHint;
    private RecyclerView recyclerView;
    private ScrollView scrollLog;
    private TextView tvDiagLog;

    private final List<DiscoveredCamera> cameras = new ArrayList<>();
    private final Set<String> selectedKeys = new HashSet<>();
    private final StringBuilder logBuffer = new StringBuilder();
    private CameraAdapter adapter;

    public LanDiscoveryDialog(@NonNull Context context, OnDeviceImportedListener importedListener) {
        super(context);
        this.importedListener = importedListener;
        this.ethHelper = new EthernetNetworkHelper(context);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        setContentView(R.layout.dialog_lan_discovery);

        if (getWindow() != null) {
            getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            int width = (int) (getContext().getResources().getDisplayMetrics().widthPixels * 0.95);
            getWindow().setLayout(width, ViewGroup.LayoutParams.WRAP_CONTENT);
        }

        tvEthStatus = findViewById(R.id.tv_lan_eth_status);
        chkBindEth = findViewById(R.id.chk_lan_bind_eth);
        chkSelectAll = findViewById(R.id.chk_lan_select_all);
        btnScan = findViewById(R.id.btn_lan_scan);
        btnBatchIp = findViewById(R.id.btn_lan_batch_ip);
        btnMountNvr = findViewById(R.id.btn_lan_mount_nvr);
        pbScanning = findViewById(R.id.pb_lan_scanning);
        tvScanHint = findViewById(R.id.tv_lan_scan_hint);
        recyclerView = findViewById(R.id.recycler_lan_devices);
        scrollLog = findViewById(R.id.scroll_lan_log);
        tvDiagLog = findViewById(R.id.tv_lan_diag_log);

        discoveryManager.setLogListener(this::appendDiagLog);

        findViewById(R.id.btn_lan_close).setOnClickListener(v -> dismiss());
        btnScan.setOnClickListener(v -> startScan());
        btnBatchIp.setOnClickListener(v -> showBatchModifyIpDialog());
        btnMountNvr.setOnClickListener(v -> showMountNvrDialog());

        chkSelectAll.setOnCheckedChangeListener((buttonView, isChecked) -> {
            selectedKeys.clear();
            if (isChecked) {
                for (DiscoveredCamera cam : cameras) {
                    selectedKeys.add(cam.getUniqueKey());
                }
            }
            adapter.notifyDataSetChanged();
        });

        recyclerView.setLayoutManager(new LinearLayoutManager(getContext()));
        adapter = new CameraAdapter();
        recyclerView.setAdapter(adapter);

        ethHelper.startMonitoring((connected, ifName, ipv4) -> {
            tvEthStatus.setText(ethHelper.getFormattedStatus());
            tvEthStatus.setTextColor(ContextCompat.getColor(
                    getContext(), connected ? R.color.status_green : R.color.status_orange));
        });
    }

    @Override
    protected void onStop() {
        super.onStop();
        discoveryManager.setLogListener(null);
        ethHelper.bindProcessToEthernet(false);
        ethHelper.stopMonitoring();
        executor.shutdownNow();
    }

    private void appendDiagLog(String msg) {
        mainHandler.post(() -> {
            if (logBuffer.length() > 4000) {
                logBuffer.delete(0, logBuffer.length() - 2000);
            }
            if (logBuffer.length() > 0) logBuffer.append("\n");
            logBuffer.append(msg);
            tvDiagLog.setText(logBuffer.toString());
            scrollLog.post(() -> scrollLog.fullScroll(View.FOCUS_DOWN));
        });
    }

    private List<DiscoveredCamera> getSelectedCameras() {
        List<DiscoveredCamera> sel = new ArrayList<>();
        for (DiscoveredCamera cam : cameras) {
            if (selectedKeys.contains(cam.getUniqueKey())) {
                sel.add(cam);
            }
        }
        return sel;
    }

    private void startScan() {
        btnScan.setEnabled(false);
        pbScanning.setVisibility(View.VISIBLE);
        tvScanHint.setText("正在通过 " + (ethHelper.isEthernetConnected() ? "Type-C 有线网卡" : "局域网") + " 扫描摄像头...");

        final EthernetNetworkHelper helperForScan = chkBindEth.isChecked() ? ethHelper : null;
        executor.execute(() -> {
            List<DiscoveredCamera> res = discoveryManager.scanAll(getContext(), helperForScan, 3500);
            mainHandler.post(() -> {
                pbScanning.setVisibility(View.GONE);
                btnScan.setEnabled(true);
                cameras.clear();
                cameras.addAll(res);
                selectedKeys.clear();
                chkSelectAll.setChecked(false);
                adapter.notifyDataSetChanged();
                tvScanHint.setText("扫描完成：共发现 " + cameras.size() + " 台设备");
            });
        });
    }

    private void showActivateDialog(DiscoveredCamera cam) {
        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("设置管理员密码（8-16位，含字母+数字等至少两类）");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        edtPwd.setTextColor(ContextCompat.getColor(getContext(), R.color.text_primary));

        new AlertDialog.Builder(getContext())
                .setTitle("激活设备 (" + cam.ip + ")")
                .setView(edtPwd)
                .setPositiveButton("激活", (d, w) -> {
                    String pwd = edtPwd.getText() != null ? edtPwd.getText().toString() : "";
                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.activateCamera(helper, cam, pwd);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            Toast.makeText(getContext(), r.message, Toast.LENGTH_LONG).show();
                            adapter.notifyDataSetChanged();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showModifyIpDialog(DiscoveredCamera cam) {
        LinearLayout box = new LinearLayout(getContext());
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(36, 16, 36, 8);

        EditText edtIp = new EditText(getContext());
        edtIp.setHint("新 IP 地址");
        edtIp.setText(cam.ip);
        box.addView(edtIp);

        EditText edtMask = new EditText(getContext());
        edtMask.setHint("子网掩码");
        edtMask.setText(cam.subnetMask.isEmpty() ? "255.255.255.0" : cam.subnetMask);
        box.addView(edtMask);

        EditText edtGw = new EditText(getContext());
        edtGw.setHint("默认网关（可留空）");
        edtGw.setText(cam.gateway);
        box.addView(edtGw);

        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("设备管理员密码");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext())
                .setTitle("修改设备 IP (" + cam.mac + ")")
                .setView(box)
                .setPositiveButton("保存并应用", (d, w) -> {
                    String newIp = edtIp.getText().toString().trim();
                    String mask = edtMask.getText().toString().trim();
                    String gw = edtGw.getText().toString().trim();
                    String pwd = edtPwd.getText().toString();
                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.modifyCameraIp(helper, cam, newIp, mask, gw, pwd);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            Toast.makeText(getContext(), r.message, Toast.LENGTH_LONG).show();
                            adapter.notifyDataSetChanged();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showBatchModifyIpDialog() {
        List<DiscoveredCamera> sel = getSelectedCameras();
        if (sel.isEmpty()) {
            Toast.makeText(getContext(), "请先勾选要批量改 IP 的设备", Toast.LENGTH_SHORT).show();
            return;
        }
        LinearLayout box = new LinearLayout(getContext());
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(36, 16, 36, 8);

        EditText edtStartIp = new EditText(getContext());
        edtStartIp.setHint("起始 IP（例如 192.168.1.101）");
        edtStartIp.setText(sel.get(0).ip);
        box.addView(edtStartIp);

        EditText edtMask = new EditText(getContext());
        edtMask.setHint("子网掩码");
        edtMask.setText("255.255.255.0");
        box.addView(edtMask);

        EditText edtGw = new EditText(getContext());
        edtGw.setHint("默认网关（可留空）");
        edtGw.setText(sel.get(0).gateway);
        box.addView(edtGw);

        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("统一管理员密码");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext())
                .setTitle("批量顺序改 IP（已选 " + sel.size() + " 台）")
                .setView(box)
                .setPositiveButton("开始批量修改", (d, w) -> {
                    String startIp = edtStartIp.getText().toString().trim();
                    String mask = edtMask.getText().toString().trim();
                    String gw = edtGw.getText().toString().trim();
                    String pwd = edtPwd.getText().toString();
                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.batchModifyIps(helper, sel, startIp, mask, gw, pwd);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            Toast.makeText(getContext(), r.message, Toast.LENGTH_LONG).show();
                            adapter.notifyDataSetChanged();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showFactoryResetDialog(DiscoveredCamera cam) {
        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("设备管理员密码");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);

        new AlertDialog.Builder(getContext())
                .setTitle("恢复出厂设置 (" + cam.ip + ")")
                .setMessage("警告：此操作将清空该设备配置（含网络 IP 与密码）并重启设备，确认继续？")
                .setView(edtPwd)
                .setPositiveButton("确认恢复出厂", (d, w) -> {
                    String pwd = edtPwd.getText() != null ? edtPwd.getText().toString() : "";
                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.factoryResetCamera(helper, cam, pwd);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            Toast.makeText(getContext(), r.message, Toast.LENGTH_LONG).show();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showMountNvrDialog() {
        List<DiscoveredCamera> sel = getSelectedCameras();
        if (sel.isEmpty()) {
            Toast.makeText(getContext(), "请先勾选要挂载的相机", Toast.LENGTH_SHORT).show();
            return;
        }
        List<DeviceInfo> hikNvrs = new ArrayList<>();
        List<String> nvrLabels = new ArrayList<>();
        for (DeviceInfo dev : DeviceManager.getInstance().getDevices()) {
            if (dev.getProtocol() == ProtocolType.HIKVISION) {
                hikNvrs.add(dev);
                nvrLabels.add(dev.getName() + " (" + dev.getIp() + ":" + dev.getPort() + ")");
            }
        }
        if (hikNvrs.isEmpty()) {
            Toast.makeText(getContext(), "设备列表中暂无海康 NVR，请先添加 NVR 设备", Toast.LENGTH_LONG).show();
            return;
        }

        LinearLayout box = new LinearLayout(getContext());
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(36, 16, 36, 8);

        Spinner spNvr = new Spinner(getContext());
        spNvr.setAdapter(new ArrayAdapter<>(getContext(), android.R.layout.simple_spinner_dropdown_item, nvrLabels));
        box.addView(spNvr);

        EditText edtUser = new EditText(getContext());
        edtUser.setHint("相机用户名（默认 admin）");
        edtUser.setText("admin");
        box.addView(edtUser);

        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("相机管理员密码（用于 NVR 拉流鉴权）");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext())
                .setTitle("挂载 " + sel.size() + " 路相机到 NVR (测试中)")
                .setView(box)
                .setPositiveButton("确认挂载", (d, w) -> {
                    int idx = spNvr.getSelectedItemPosition();
                    if (idx < 0 || idx >= hikNvrs.size()) return;
                    DeviceInfo targetNvr = hikNvrs.get(idx);
                    String camUser = edtUser.getText().toString().trim();
                    if (camUser.isEmpty()) camUser = "admin";
                    String camPass = edtPwd.getText().toString();

                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    final String finalCamUser = camUser;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.mountCamerasToNvr(helper, targetNvr, sel, finalCamUser, camPass);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            new AlertDialog.Builder(getContext())
                                    .setTitle(r.success ? "挂载完成" : "挂载失败")
                                    .setMessage(r.message)
                                    .setPositiveButton("确定", null)
                                    .show();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void importToDeviceManager(DiscoveredCamera cam) {
        LinearLayout box = new LinearLayout(getContext());
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(36, 16, 36, 8);

        EditText edtName = new EditText(getContext());
        edtName.setHint("设备名称");
        edtName.setText((cam.model.isEmpty() ? cam.discoverySource : cam.model) + " (" + cam.ip + ")");
        box.addView(edtName);

        EditText edtUser = new EditText(getContext());
        edtUser.setHint("用户名");
        edtUser.setText("admin");
        box.addView(edtUser);

        EditText edtPwd = new EditText(getContext());
        edtPwd.setHint("设备密码");
        edtPwd.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext())
                .setTitle("导入到设备列表 (" + cam.ip + ":" + cam.port + ")")
                .setView(box)
                .setPositiveButton("添加", (d, w) -> {
                    DeviceInfo dev = new DeviceInfo(
                            null,
                            edtName.getText().toString().trim(),
                            cam.ip,
                            cam.port,
                            edtUser.getText().toString().trim(),
                            edtPwd.getText().toString(),
                            cam.protocol
                    );
                    DeviceManager.getInstance().addDevice(dev);
                    Toast.makeText(getContext(), "已添加到设备列表: " + dev.getName(), Toast.LENGTH_SHORT).show();
                    if (importedListener != null) {
                        importedListener.onDeviceImported();
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private class CameraAdapter extends RecyclerView.Adapter<CameraAdapter.VH> {

        @NonNull
        @Override
        public VH onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            LinearLayout root = new LinearLayout(parent.getContext());
            root.setOrientation(LinearLayout.VERTICAL);
            root.setPadding(12, 10, 12, 10);
            RecyclerView.LayoutParams lp = new RecyclerView.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.bottomMargin = 6;
            root.setLayoutParams(lp);
            root.setBackgroundColor(ContextCompat.getColor(parent.getContext(), R.color.surveillance_card_alt));

            LinearLayout headerRow = new LinearLayout(parent.getContext());
            headerRow.setOrientation(LinearLayout.HORIZONTAL);
            headerRow.setGravity(android.view.Gravity.CENTER_VERTICAL);

            CheckBox chkSelect = new CheckBox(parent.getContext());
            headerRow.addView(chkSelect);

            TextView tvTitle = new TextView(parent.getContext());
            tvTitle.setTextColor(ContextCompat.getColor(parent.getContext(), R.color.text_primary));
            tvTitle.setTextSize(13);
            tvTitle.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            headerRow.addView(tvTitle);
            root.addView(headerRow);

            TextView tvSub = new TextView(parent.getContext());
            tvSub.setTextColor(ContextCompat.getColor(parent.getContext(), R.color.text_secondary));
            tvSub.setTextSize(11);
            root.addView(tvSub);

            LinearLayout actions = new LinearLayout(parent.getContext());
            actions.setOrientation(LinearLayout.HORIZONTAL);
            actions.setPadding(0, 8, 0, 0);

            Button btnAct = createActionChip(parent.getContext(), "激活", R.color.primary_light, true);
            actions.addView(btnAct);

            Button btnIp = createActionChip(parent.getContext(), "改 IP", R.color.text_primary, true);
            actions.addView(btnIp);

            Button btnReset = createActionChip(parent.getContext(), "恢复出厂", R.color.status_red, true);
            actions.addView(btnReset);

            Button btnAdd = createActionChip(parent.getContext(), "添加设备", R.color.primary_light, false);
            actions.addView(btnAdd);

            root.addView(actions);
            return new VH(root, chkSelect, tvTitle, tvSub, btnAct, btnIp, btnReset, btnAdd);
        }

        @Override
        public void onBindViewHolder(@NonNull VH h, int position) {
            DiscoveredCamera cam = cameras.get(position);
            String key = cam.getUniqueKey();
            h.chkSelect.setOnCheckedChangeListener(null);
            h.chkSelect.setChecked(selectedKeys.contains(key));
            h.chkSelect.setOnCheckedChangeListener((btn, isChecked) -> {
                if (isChecked) selectedKeys.add(key);
                else selectedKeys.remove(key);
            });

            String stateStr = cam.activated ? "已激活" : "未激活";
            h.tvTitle.setText("[" + cam.discoverySource + "] " + cam.ip + ":" + cam.port + " · " + stateStr);
            h.tvSub.setText("型号: " + (cam.model.isEmpty() ? "-" : cam.model)
                    + " | MAC: " + (cam.mac.isEmpty() ? "-" : cam.mac)
                    + (cam.serialNumber.isEmpty() ? "" : " | SN: " + cam.serialNumber));

            h.btnAct.setVisibility(cam.activated ? View.GONE : View.VISIBLE);
            h.btnAct.setOnClickListener(v -> showActivateDialog(cam));
            h.btnIp.setOnClickListener(v -> showModifyIpDialog(cam));
            h.btnReset.setOnClickListener(v -> showFactoryResetDialog(cam));
            h.btnAdd.setOnClickListener(v -> importToDeviceManager(cam));
        }

        @Override
        public int getItemCount() {
            return cameras.size();
        }

        private Button createActionChip(Context ctx, String text, int textColorRes, boolean addEndMargin) {
            float d = ctx.getResources().getDisplayMetrics().density;
            Button b = new Button(ctx);
            b.setText(text);
            b.setTextSize(11);
            b.setTextColor(ContextCompat.getColor(ctx, textColorRes));
            b.setBackgroundResource(R.drawable.bg_control_button);
            b.setMinHeight(0);
            b.setMinimumHeight(0);
            b.setMinWidth(0);
            b.setMinimumWidth(0);
            b.setAllCaps(false);
            b.setPadding((int) (10 * d), (int) (4 * d), (int) (10 * d), (int) (4 * d));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, (int) (34 * d));
            if (addEndMargin) {
                lp.setMarginEnd((int) (8 * d));
            }
            b.setLayoutParams(lp);
            return b;
        }

        class VH extends RecyclerView.ViewHolder {
            final CheckBox chkSelect;
            final TextView tvTitle, tvSub;
            final Button btnAct, btnIp, btnReset, btnAdd;

            VH(View itemView, CheckBox chkSelect, TextView tvTitle, TextView tvSub,
               Button btnAct, Button btnIp, Button btnReset, Button btnAdd) {
                super(itemView);
                this.chkSelect = chkSelect;
                this.tvTitle = tvTitle;
                this.tvSub = tvSub;
                this.btnAct = btnAct;
                this.btnIp = btnIp;
                this.btnReset = btnReset;
                this.btnAdd = btnAdd;
            }
        }
    }
}
