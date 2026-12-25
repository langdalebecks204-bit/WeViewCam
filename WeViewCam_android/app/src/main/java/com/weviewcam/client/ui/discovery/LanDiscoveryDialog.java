package com.weviewcam.client.ui.discovery;

import android.app.AlertDialog;
import android.app.Dialog;
import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.AdapterView;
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
    private EditText edtSearch;
    private Spinner spFilterBrand;
    private Spinner spFilterStatus;
    private RecyclerView recyclerView;
    private ScrollView scrollLog;
    private TextView tvDiagLog;

    private final List<DiscoveredCamera> allCameras = new ArrayList<>();
    private final List<DiscoveredCamera> cameras = new ArrayList<>();
    private final Set<String> selectedKeys = new HashSet<>();
    private final StringBuilder logBuffer = new StringBuilder();
    private CameraAdapter adapter;
    private boolean updatingSelectAll = false;

    public LanDiscoveryDialog(@NonNull Context context, OnDeviceImportedListener importedListener) {
        super(context);
        this.importedListener = importedListener;
        this.ethHelper = new EthernetNetworkHelper(context);
        this.discoveryManager.setContext(context);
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
        edtSearch = findViewById(R.id.edt_lan_search);
        spFilterBrand = findViewById(R.id.sp_lan_filter_brand);
        spFilterStatus = findViewById(R.id.sp_lan_filter_status);
        recyclerView = findViewById(R.id.recycler_lan_devices);
        scrollLog = findViewById(R.id.scroll_lan_log);
        tvDiagLog = findViewById(R.id.tv_lan_diag_log);

        setupFilters();

        discoveryManager.setLogListener(this::appendDiagLog);

        findViewById(R.id.btn_lan_close).setOnClickListener(v -> dismiss());
        btnScan.setOnClickListener(v -> startScan());
        btnBatchIp.setOnClickListener(v -> showBatchModifyIpDialog());
        btnMountNvr.setOnClickListener(v -> showMountNvrDialog());

        chkSelectAll.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (updatingSelectAll) return;
            for (DiscoveredCamera cam : cameras) {
                if (isChecked) selectedKeys.add(cam.getUniqueKey());
                else selectedKeys.remove(cam.getUniqueKey());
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

    private void setupFilters() {
        String[] brands = new String[]{
                getContext().getString(R.string.lan_disc_filter_brand_all),
                getContext().getString(R.string.lan_disc_filter_brand_hik),
                getContext().getString(R.string.lan_disc_filter_brand_dahua),
                getContext().getString(R.string.lan_disc_filter_brand_onvif)
        };
        ArrayAdapter<String> brandAdapter = new ArrayAdapter<>(getContext(), R.layout.item_spinner_dark, brands);
        brandAdapter.setDropDownViewResource(R.layout.item_spinner_dark);
        spFilterBrand.setAdapter(brandAdapter);

        String[] statuses = new String[]{
                getContext().getString(R.string.lan_disc_filter_status_all),
                getContext().getString(R.string.lan_disc_filter_status_unactivated),
                getContext().getString(R.string.lan_disc_filter_status_activated)
        };
        ArrayAdapter<String> statusAdapter = new ArrayAdapter<>(getContext(), R.layout.item_spinner_dark, statuses);
        statusAdapter.setDropDownViewResource(R.layout.item_spinner_dark);
        spFilterStatus.setAdapter(statusAdapter);

        AdapterView.OnItemSelectedListener listener = new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                applyFilters();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
                applyFilters();
            }
        };
        spFilterBrand.setOnItemSelectedListener(listener);
        spFilterStatus.setOnItemSelectedListener(listener);

        edtSearch.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable s) {
                applyFilters();
            }
        });
    }

    private void applyFilters() {
        String query = edtSearch != null && edtSearch.getText() != null
                ? edtSearch.getText().toString().trim().toLowerCase(java.util.Locale.US)
                : "";
        int brandPos = spFilterBrand != null ? spFilterBrand.getSelectedItemPosition() : 0;
        int statusPos = spFilterStatus != null ? spFilterStatus.getSelectedItemPosition() : 0;

        cameras.clear();
        for (DiscoveredCamera cam : allCameras) {
            if (brandPos == 1 && cam.protocol != ProtocolType.HIKVISION) continue;
            if (brandPos == 2 && cam.protocol != ProtocolType.DAHUA) continue;
            if (brandPos == 3 && cam.protocol != ProtocolType.ONVIF) continue;

            if (statusPos == 1 && cam.activated) continue;
            if (statusPos == 2 && !cam.activated) continue;

            if (!query.isEmpty()) {
                String hay = (cam.ip + " " + cam.port + " " + cam.model + " "
                        + cam.mac + " " + cam.serialNumber + " " + cam.discoverySource)
                        .toLowerCase(java.util.Locale.US);
                if (!hay.contains(query)) continue;
            }
            cameras.add(cam);
        }

        if (adapter != null) {
            adapter.notifyDataSetChanged();
        }
        syncSelectAllCheckbox();
        if (!allCameras.isEmpty()) {
            if (cameras.size() == allCameras.size()) {
                tvScanHint.setText(getContext().getString(R.string.lan_disc_scan_done, allCameras.size()));
            } else {
                tvScanHint.setText(getContext().getString(
                        R.string.lan_disc_scan_filtered_fmt, cameras.size(), allCameras.size()));
            }
        }
    }

    private void syncSelectAllCheckbox() {
        if (chkSelectAll == null) return;
        updatingSelectAll = true;
        boolean allChecked = !cameras.isEmpty();
        for (DiscoveredCamera cam : cameras) {
            if (!selectedKeys.contains(cam.getUniqueKey())) {
                allChecked = false;
                break;
            }
        }
        chkSelectAll.setChecked(allChecked);
        updatingSelectAll = false;
    }

    private EditText createStyledEditText(int hintRes, boolean isPassword) {
        float d = getContext().getResources().getDisplayMetrics().density;
        EditText edt = new EditText(getContext());
        edt.setHint(hintRes);
        edt.setSingleLine(true);
        edt.setTextColor(ContextCompat.getColor(getContext(), R.color.text_primary));
        edt.setHintTextColor(ContextCompat.getColor(getContext(), R.color.text_secondary));
        edt.setBackgroundColor(ContextCompat.getColor(getContext(), R.color.surveillance_bg));
        edt.setPadding((int) (12 * d), (int) (10 * d), (int) (12 * d), (int) (10 * d));
        if (isPassword) {
            edt.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        }
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = (int) (6 * d);
        lp.bottomMargin = (int) (2 * d);
        edt.setLayoutParams(lp);
        return edt;
    }

    private LinearLayout createDialogContainer() {
        float d = getContext().getResources().getDisplayMetrics().density;
        LinearLayout box = new LinearLayout(getContext());
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding((int) (18 * d), (int) (10 * d), (int) (18 * d), (int) (4 * d));
        return box;
    }

    private void startScan() {
        btnScan.setEnabled(false);
        pbScanning.setVisibility(View.VISIBLE);
        String via = getContext().getString(ethHelper.isEthernetConnected() ? R.string.lan_disc_nic_usb : R.string.lan_disc_nic_lan);
        tvScanHint.setText(getContext().getString(R.string.lan_disc_scanning_fmt, via));

        final EthernetNetworkHelper helperForScan = chkBindEth.isChecked() ? ethHelper : null;
        executor.execute(() -> {
            List<DiscoveredCamera> res = discoveryManager.scanAll(getContext(), helperForScan, 3500);
            mainHandler.post(() -> {
                pbScanning.setVisibility(View.GONE);
                btnScan.setEnabled(true);
                allCameras.clear();
                allCameras.addAll(res);
                selectedKeys.clear();
                applyFilters();
                if (allCameras.isEmpty()) {
                    tvScanHint.setText(getContext().getString(R.string.lan_disc_scan_done, 0));
                }
            });
        });
    }

    private void showActivateDialog(DiscoveredCamera cam) {
        LinearLayout box = createDialogContainer();
        EditText edtPwd = createStyledEditText(R.string.lan_disc_set_admin_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_activate_title, cam.ip))
                .setView(box)
                .setPositiveButton(R.string.lan_disc_activate_btn, (d, w) -> {
                    String pwd = edtPwd.getText() != null ? edtPwd.getText().toString() : "";
                    pbScanning.setVisibility(View.VISIBLE);
                    EthernetNetworkHelper helper = chkBindEth.isChecked() ? ethHelper : null;
                    executor.execute(() -> {
                        LanDeviceDiscoveryManager.OperationResult r =
                                discoveryManager.activateCamera(helper, cam, pwd);
                        mainHandler.post(() -> {
                            pbScanning.setVisibility(View.GONE);
                            Toast.makeText(getContext(), r.message, Toast.LENGTH_LONG).show();
                            applyFilters();
                        });
                    });
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void showModifyIpDialog(DiscoveredCamera cam) {
        LinearLayout box = createDialogContainer();

        EditText edtIp = createStyledEditText(R.string.lan_disc_new_ip_hint, false);
        edtIp.setText(cam.ip);
        box.addView(edtIp);

        EditText edtMask = createStyledEditText(R.string.lan_disc_netmask_hint, false);
        edtMask.setText(cam.subnetMask.isEmpty() ? "255.255.255.0" : cam.subnetMask);
        box.addView(edtMask);

        EditText edtGw = createStyledEditText(R.string.lan_disc_gateway_hint, false);
        edtGw.setText(cam.gateway);
        box.addView(edtGw);

        EditText edtPwd = createStyledEditText(R.string.lan_disc_admin_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_modify_ip_title, cam.mac))
                .setView(box)
                .setPositiveButton(R.string.lan_disc_save_apply, (d, w) -> {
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
                            applyFilters();
                        });
                    });
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void showBatchModifyIpDialog() {
        List<DiscoveredCamera> sel = getSelectedCameras();
        if (sel.isEmpty()) {
            Toast.makeText(getContext(), R.string.lan_disc_select_batch_ip, Toast.LENGTH_SHORT).show();
            return;
        }
        LinearLayout box = createDialogContainer();

        EditText edtStartIp = createStyledEditText(R.string.lan_disc_start_ip_hint, false);
        edtStartIp.setText(sel.get(0).ip);
        box.addView(edtStartIp);

        EditText edtMask = createStyledEditText(R.string.lan_disc_netmask_hint, false);
        edtMask.setText("255.255.255.0");
        box.addView(edtMask);

        EditText edtGw = createStyledEditText(R.string.lan_disc_gateway_hint, false);
        edtGw.setText(sel.get(0).gateway);
        box.addView(edtGw);

        EditText edtPwd = createStyledEditText(R.string.lan_disc_unified_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_batch_ip_title, sel.size()))
                .setView(box)
                .setPositiveButton(R.string.lan_disc_start_batch_modify, (d, w) -> {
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
                            applyFilters();
                        });
                    });
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void showFactoryResetDialog(DiscoveredCamera cam) {
        LinearLayout box = createDialogContainer();
        EditText edtPwd = createStyledEditText(R.string.lan_disc_admin_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_reset_title, cam.ip))
                .setMessage(R.string.lan_disc_reset_msg)
                .setView(box)
                .setPositiveButton(R.string.lan_disc_reset_confirm, (d, w) -> {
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
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void showMountNvrDialog() {
        List<DiscoveredCamera> sel = getSelectedCameras();
        if (sel.isEmpty()) {
            Toast.makeText(getContext(), R.string.lan_disc_select_mount, Toast.LENGTH_SHORT).show();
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
            Toast.makeText(getContext(), R.string.lan_disc_no_hik_nvr, Toast.LENGTH_LONG).show();
            return;
        }

        LinearLayout box = createDialogContainer();

        Spinner spNvr = new Spinner(getContext());
        ArrayAdapter<String> nvrAdapter = new ArrayAdapter<>(getContext(), R.layout.item_spinner_dark, nvrLabels);
        nvrAdapter.setDropDownViewResource(R.layout.item_spinner_dark);
        spNvr.setAdapter(nvrAdapter);
        spNvr.setBackgroundColor(ContextCompat.getColor(getContext(), R.color.surveillance_card_alt));
        spNvr.setPopupBackgroundResource(R.color.surveillance_card);
        box.addView(spNvr);

        EditText edtUser = createStyledEditText(R.string.lan_disc_cam_user_hint, false);
        edtUser.setText("admin");
        box.addView(edtUser);

        EditText edtPwd = createStyledEditText(R.string.lan_disc_cam_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_mount_title, sel.size()))
                .setView(box)
                .setPositiveButton(R.string.lan_disc_mount_confirm, (d, w) -> {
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
                            new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                                    .setTitle(r.success ? R.string.lan_disc_mount_done : R.string.lan_disc_mount_fail)
                                    .setMessage(r.message)
                                    .setPositiveButton(R.string.ok, null)
                                    .show();
                        });
                    });
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void importToDeviceManager(DiscoveredCamera cam) {
        LinearLayout box = createDialogContainer();

        EditText edtName = createStyledEditText(R.string.device_name, false);
        edtName.setText((cam.model.isEmpty() ? cam.discoverySource : cam.model) + " (" + cam.ip + ")");
        box.addView(edtName);

        EditText edtUser = createStyledEditText(R.string.username_short, false);
        edtUser.setText("admin");
        box.addView(edtUser);

        EditText edtPwd = createStyledEditText(R.string.lan_disc_admin_pwd_hint, true);
        box.addView(edtPwd);

        new AlertDialog.Builder(getContext(), R.style.DarkAlertDialog)
                .setTitle(getContext().getString(R.string.lan_disc_import_title, cam.ip, cam.port))
                .setView(box)
                .setPositiveButton(R.string.add, (d, w) -> {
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
                    Toast.makeText(getContext(), getContext().getString(R.string.lan_disc_added_toast, dev.getName()), Toast.LENGTH_SHORT).show();
                    if (importedListener != null) {
                        importedListener.onDeviceImported();
                    }
                })
                .setNegativeButton(R.string.cancel, null)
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

            Button btnAct = createActionChip(parent.getContext(), getContext().getString(R.string.lan_disc_chip_activate), R.color.primary_light, true);
            actions.addView(btnAct);

            Button btnIp = createActionChip(parent.getContext(), getContext().getString(R.string.lan_disc_chip_modify_ip), R.color.text_primary, true);
            actions.addView(btnIp);

            Button btnReset = createActionChip(parent.getContext(), getContext().getString(R.string.lan_disc_chip_reset), R.color.status_red, true);
            actions.addView(btnReset);

            Button btnAdd = createActionChip(parent.getContext(), getContext().getString(R.string.lan_disc_chip_add), R.color.primary_light, false);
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
                syncSelectAllCheckbox();
            });

            String stateStr = getContext().getString(cam.activated ? R.string.lan_disc_activated : R.string.lan_disc_unactivated);
            h.tvTitle.setText("[" + cam.discoverySource + "] " + cam.ip + ":" + cam.port + " · " + stateStr);
            h.tvSub.setText(getContext().getString(R.string.lan_disc_sub_fmt,
                    (cam.model.isEmpty() ? "-" : cam.model),
                    (cam.mac.isEmpty() ? "-" : cam.mac),
                    cam.serialNumber.isEmpty() ? "-" : cam.serialNumber));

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
