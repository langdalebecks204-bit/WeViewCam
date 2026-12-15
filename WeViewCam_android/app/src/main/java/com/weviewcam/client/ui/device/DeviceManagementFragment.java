package com.weviewcam.client.ui.device;

import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.FileProvider;
import androidx.fragment.app.Fragment;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.weviewcam.client.R;
import com.weviewcam.client.core.manager.DeviceManager;
import com.weviewcam.client.core.model.DeviceInfo;
import com.weviewcam.client.core.util.DeviceExcelHelper;
import com.weviewcam.client.ui.MainActivity;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;

public class DeviceManagementFragment extends Fragment {
    private RecyclerView recyclerView;
    private DeviceAdapter adapter;
    private DeviceManager deviceManager;
    private final List<DeviceInfo> deviceList = new ArrayList<>();
    private List<DeviceInfo> pendingExportDevices = null;

    private ActivityResultLauncher<String> exportDocumentLauncher;
    private ActivityResultLauncher<String> exportXlsxLauncher;
    private ActivityResultLauncher<String> exportCsvLauncher;
    private ActivityResultLauncher<String> exportTemplateLauncher;
    private ActivityResultLauncher<String[]> importDocumentLauncher;

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        exportDocumentLauncher = registerForActivityResult(
                new ActivityResultContracts.CreateDocument("application/json"),
                uri -> {
                    if (uri != null) {
                        writeBackupToUri(uri);
                    }
                }
        );

        exportXlsxLauncher = registerForActivityResult(
                new ActivityResultContracts.CreateDocument("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                uri -> {
                    if (uri != null) {
                        writeXlsxToUri(uri, false);
                    }
                }
        );

        exportCsvLauncher = registerForActivityResult(
                new ActivityResultContracts.CreateDocument("text/csv"),
                uri -> {
                    if (uri != null) {
                        writeCsvToUri(uri);
                    }
                }
        );

        exportTemplateLauncher = registerForActivityResult(
                new ActivityResultContracts.CreateDocument("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                uri -> {
                    if (uri != null) {
                        writeXlsxToUri(uri, true);
                    }
                }
        );

        importDocumentLauncher = registerForActivityResult(
                new ActivityResultContracts.OpenDocument(),
                uri -> {
                    if (uri != null) {
                        readBackupFromUri(uri);
                    }
                }
        );
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        return inflater.inflate(R.layout.fragment_device_management, container, false);
    }

    private Button btnAutoRefresh;
    private final DeviceManager.OnDeviceChangeListener deviceChangeListener = this::loadDevices;

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        deviceManager = DeviceManager.getInstance(requireContext());

        recyclerView = view.findViewById(R.id.recycler_devices);
        recyclerView.setLayoutManager(new LinearLayoutManager(requireContext()));
        adapter = new DeviceAdapter();
        recyclerView.setAdapter(adapter);

        TextView tvTitle = view.findViewById(R.id.tv_device_center_title);
        if (tvTitle != null) {
            tvTitle.setText(getString(R.string.device_center_title_ver, MainActivity.getAppVersionName(requireContext())));
        }

        Button btnLan = view.findViewById(R.id.btn_lan_discovery);
        if (btnLan != null) {
            btnLan.setOnClickListener(v -> new com.weviewcam.client.ui.discovery.LanDiscoveryDialog(
                    requireContext(), this::loadDevices).show());
        }

        Button btnAdd = view.findViewById(R.id.btn_add_device);
        btnAdd.setOnClickListener(v -> showAddDeviceDialog());

        btnAutoRefresh = view.findViewById(R.id.btn_auto_refresh);
        if (btnAutoRefresh != null) {
            updateAutoRefreshBtnText();
            btnAutoRefresh.setOnClickListener(v -> showAutoRefreshSettingsDialog());
        }

        Button btnBackup = view.findViewById(R.id.btn_backup_devices);
        if (btnBackup != null) {
            btnBackup.setOnClickListener(v -> showBackupOptionsDialog());
        }

        Button btnImport = view.findViewById(R.id.btn_import_devices);
        if (btnImport != null) {
            btnImport.setOnClickListener(v -> showImportOptionsDialog());
        }

        deviceManager.addOnDeviceChangeListener(deviceChangeListener);
        loadDevices();
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        if (deviceManager != null) {
            deviceManager.removeOnDeviceChangeListener(deviceChangeListener);
        }
    }

    private void updateAutoRefreshBtnText() {
        if (btnAutoRefresh == null || deviceManager == null) return;
        int sec = deviceManager.getRefreshIntervalSec();
        if (sec <= 0) {
            btnAutoRefresh.setText(R.string.auto_refresh_off);
        } else {
            btnAutoRefresh.setText(getString(R.string.auto_refresh_sec, sec));
        }
    }

    private void showAutoRefreshSettingsDialog() {
        int currentSec = deviceManager.getRefreshIntervalSec();
        final int[] intervals = new int[]{0, 30, 60, 120, 300, -1};
        String[] options = new String[]{
                (currentSec == 0 ? "● " : "○ ") + getString(R.string.auto_refresh_opt_off),
                (currentSec == 30 ? "● " : "○ ") + getString(R.string.auto_refresh_opt_30),
                (currentSec == 60 ? "● " : "○ ") + getString(R.string.auto_refresh_opt_60),
                (currentSec == 120 ? "● " : "○ ") + getString(R.string.auto_refresh_opt_120),
                (currentSec == 300 ? "● " : "○ ") + getString(R.string.auto_refresh_opt_300),
                getString(R.string.auto_refresh_opt_now)
        };

        new AlertDialog.Builder(requireContext())
                .setTitle(R.string.auto_refresh_title)
                .setItems(options, (dialog, which) -> {
                    int chosen = intervals[which];
                    if (chosen == -1) {
                        Toast.makeText(getContext(), R.string.refreshing_all_toast, Toast.LENGTH_SHORT).show();
                        deviceManager.refreshAllDevicesStatus(() -> {
                            loadDevices();
                            Toast.makeText(getContext(), R.string.refreshed_all_toast, Toast.LENGTH_SHORT).show();
                        });
                    } else {
                        deviceManager.setRefreshIntervalSec(chosen);
                        updateAutoRefreshBtnText();
                        String msg = chosen == 0
                                ? getString(R.string.auto_refresh_disabled_toast)
                                : getString(R.string.auto_refresh_enabled_toast, chosen);
                        Toast.makeText(getContext(), msg, Toast.LENGTH_SHORT).show();
                    }
                })
                .setNegativeButton(R.string.close, null)
                .show();
    }

    private void showBackupOptionsDialog() {
        if (deviceList.isEmpty()) {
            Toast.makeText(getContext(), R.string.no_devices_to_export, Toast.LENGTH_SHORT).show();
            return;
        }

        int size = deviceList.size();
        String[] deviceNames = new String[size];
        final boolean[] checkedItems = new boolean[size];
        for (int i = 0; i < size; i++) {
            DeviceInfo d = deviceList.get(i);
            deviceNames[i] = d.getName() + " (" + d.getIp() + " | " + d.getChannels().size() + " CH)";
            checkedItems[i] = true;
        }

        AlertDialog dialog = new AlertDialog.Builder(requireContext())
                .setTitle(R.string.select_devices_export_title)
                .setMultiChoiceItems(deviceNames, checkedItems, (d, which, isChecked) -> checkedItems[which] = isChecked)
                .setPositiveButton(R.string.next_step, null)
                .setNeutralButton(R.string.select_all_toggle, null)
                .setNegativeButton(R.string.cancel, null)
                .create();

        dialog.setOnShowListener(dInterface -> {
            Button btnPositive = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            btnPositive.setOnClickListener(v -> {
                List<DeviceInfo> selected = new ArrayList<>();
                for (int i = 0; i < checkedItems.length; i++) {
                    if (checkedItems[i]) {
                        selected.add(deviceList.get(i));
                    }
                }
                if (selected.isEmpty()) {
                    Toast.makeText(getContext(), R.string.select_at_least_one_device, Toast.LENGTH_SHORT).show();
                    return;
                }
                dialog.dismiss();
                showBackupTargetOptionsDialog(selected);
            });

            Button btnNeutral = dialog.getButton(AlertDialog.BUTTON_NEUTRAL);
            btnNeutral.setOnClickListener(v -> {
                boolean allChecked = true;
                for (boolean b : checkedItems) {
                    if (!b) {
                        allChecked = false;
                        break;
                    }
                }
                boolean newState = !allChecked;
                for (int i = 0; i < checkedItems.length; i++) {
                    checkedItems[i] = newState;
                    dialog.getListView().setItemChecked(i, newState);
                }
            });
        });

        dialog.show();
    }

    private void showBackupTargetOptionsDialog(List<DeviceInfo> targetDevices) {
        if (targetDevices == null || targetDevices.isEmpty()) {
            return;
        }

        String title = targetDevices.size() == 1
                ? getString(R.string.export_single_title, targetDevices.get(0).getName())
                : getString(R.string.export_multi_title, targetDevices.size());

        String[] options = new String[]{
                getString(R.string.export_opt_xlsx),
                getString(R.string.export_opt_csv),
                getString(R.string.export_opt_share_xlsx),
                getString(R.string.export_opt_json),
                getString(R.string.export_opt_share_json),
                getString(R.string.export_opt_copy_json)
        };
        new AlertDialog.Builder(requireContext())
                .setTitle(title)
                .setItems(options, (dialog, which) -> {
                    String timeStamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(new Date());
                    String prefix = targetDevices.size() == 1
                            ? "weviewcam_" + targetDevices.get(0).getName().replaceAll("[\\\\/:*?\"<>|\\s]", "_")
                            : "weviewcam_devices";
                    if (which == 0) {
                        pendingExportDevices = targetDevices;
                        exportXlsxLauncher.launch(prefix + "_" + timeStamp + ".xlsx");
                    } else if (which == 1) {
                        pendingExportDevices = targetDevices;
                        exportCsvLauncher.launch(prefix + "_" + timeStamp + ".csv");
                    } else if (which == 2) {
                        shareXlsxFile(targetDevices, false);
                    } else if (which == 3) {
                        pendingExportDevices = targetDevices;
                        exportDocumentLauncher.launch(prefix + "_" + timeStamp + ".json");
                    } else if (which == 4) {
                        shareBackupFile(targetDevices);
                    } else if (which == 5) {
                        copyBackupToClipboard(targetDevices);
                    }
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void copyBackupToClipboard(List<DeviceInfo> targetDevices) {
        try {
            String json = deviceManager.exportDevicesJson(targetDevices);
            android.content.ClipboardManager cm = (android.content.ClipboardManager) requireContext().getSystemService(android.content.Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                android.content.ClipData clip = android.content.ClipData.newPlainText("WeViewCam Backup", json);
                cm.setPrimaryClip(clip);
                Toast.makeText(getContext(), getString(R.string.copied_json_toast, targetDevices.size()), Toast.LENGTH_LONG).show();
            }
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.copy_failed_toast, e.getMessage()), Toast.LENGTH_SHORT).show();
        }
    }

    private void writeBackupToUri(Uri uri) {
        try {
            List<DeviceInfo> target = pendingExportDevices != null ? pendingExportDevices : deviceList;
            String json = deviceManager.exportDevicesJson(target);
            byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = requireContext().getContentResolver().openOutputStream(uri, "rwt")) {
                if (os == null) {
                    throw new java.io.IOException(getString(R.string.cannot_open_output_stream));
                }
                os.write(bytes);
                os.flush();
                if (os instanceof FileOutputStream) {
                    try {
                        ((FileOutputStream) os).getFD().sync();
                    } catch (Exception ignored) {}
                }
            }
            Toast.makeText(getContext(), getString(R.string.backup_saved_toast, target.size(), bytes.length), Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.save_backup_failed, e.getMessage()), Toast.LENGTH_LONG).show();
        } finally {
            pendingExportDevices = null;
        }
    }

    private void shareBackupFile(List<DeviceInfo> targetDevices) {
        try {
            File cacheDir = new File(requireContext().getCacheDir(), "backups");
            if (!cacheDir.exists() && !cacheDir.mkdirs()) {
                throw new IllegalStateException("无法创建临时备份目录");
            }
            String fileName = "weviewcam_devices_backup.json";
            if (targetDevices.size() == 1) {
                String safeName = targetDevices.get(0).getName().replaceAll("[\\\\/:*?\"<>|\\s]", "_");
                fileName = "weviewcam_backup_" + safeName + ".json";
            }
            File backupFile = new File(cacheDir, fileName);
            String json = deviceManager.exportDevicesJson(targetDevices);
            byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
            try (FileOutputStream fos = new FileOutputStream(backupFile)) {
                fos.write(bytes);
                fos.flush();
                try {
                    fos.getFD().sync();
                } catch (Exception ignored) {}
            }

            Uri contentUri = FileProvider.getUriForFile(
                    requireContext(),
                    requireContext().getPackageName() + ".fileprovider",
                    backupFile
            );

            Intent shareIntent = new Intent(Intent.ACTION_SEND);
            shareIntent.setType("application/json");
            shareIntent.putExtra(Intent.EXTRA_STREAM, contentUri);
            String title = targetDevices.size() == 1
                    ? getString(R.string.share_backup_subject_single, targetDevices.get(0).getName())
                    : getString(R.string.share_backup_subject_multi, targetDevices.size());
            shareIntent.putExtra(Intent.EXTRA_SUBJECT, title);
            shareIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(shareIntent, getString(R.string.share_backup_chooser)));
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.share_failed_toast, e.getMessage()), Toast.LENGTH_LONG).show();
        }
    }

    private void showImportOptionsDialog() {
        String[] options = new String[]{
                getString(R.string.import_opt_file),
                getString(R.string.import_opt_save_tpl),
                getString(R.string.import_opt_share_tpl)
        };
        new AlertDialog.Builder(requireContext())
                .setTitle(R.string.import_title)
                .setItems(options, (dialog, which) -> {
                    if (which == 0) {
                        importDocumentLauncher.launch(new String[]{
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                "text/csv",
                                "text/comma-separated-values",
                                "application/json",
                                "text/*",
                                "*/*"
                        });
                    } else if (which == 1) {
                        exportTemplateLauncher.launch("weviewcam_import_template.xlsx");
                    } else if (which == 2) {
                        shareXlsxFile(null, true);
                    }
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void writeXlsxToUri(Uri uri, boolean isTemplate) {
        try {
            List<DeviceInfo> target = pendingExportDevices != null ? pendingExportDevices : deviceList;
            try (OutputStream os = requireContext().getContentResolver().openOutputStream(uri, "rwt")) {
                if (os == null) {
                    throw new java.io.IOException(getString(R.string.cannot_open_output_stream));
                }
                if (isTemplate) {
                    DeviceExcelHelper.generateTemplateXlsx(os);
                    Toast.makeText(getContext(), R.string.tpl_saved_toast, Toast.LENGTH_LONG).show();
                } else {
                    DeviceExcelHelper.exportDevicesToXlsx(target, os);
                    Toast.makeText(getContext(), getString(R.string.xlsx_exported_toast, target.size()), Toast.LENGTH_LONG).show();
                }
            }
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.xlsx_export_failed, e.getMessage()), Toast.LENGTH_LONG).show();
        } finally {
            pendingExportDevices = null;
        }
    }

    private void writeCsvToUri(Uri uri) {
        try {
            List<DeviceInfo> target = pendingExportDevices != null ? pendingExportDevices : deviceList;
            try (OutputStream os = requireContext().getContentResolver().openOutputStream(uri, "rwt")) {
                if (os == null) {
                    throw new java.io.IOException(getString(R.string.cannot_open_output_stream));
                }
                DeviceExcelHelper.exportDevicesToCsv(target, os);
            }
            Toast.makeText(getContext(), getString(R.string.csv_exported_toast, target.size()), Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.csv_export_failed, e.getMessage()), Toast.LENGTH_LONG).show();
        } finally {
            pendingExportDevices = null;
        }
    }

    private void shareXlsxFile(@Nullable List<DeviceInfo> targetDevices, boolean isTemplate) {
        try {
            File cacheDir = new File(requireContext().getCacheDir(), "backups");
            if (!cacheDir.exists() && !cacheDir.mkdirs()) {
                throw new IllegalStateException("无法创建临时目录");
            }
            String fileName = isTemplate ? "weviewcam_import_template.xlsx" : "weviewcam_devices_export.xlsx";
            File outFile = new File(cacheDir, fileName);
            try (FileOutputStream fos = new FileOutputStream(outFile)) {
                if (isTemplate) {
                    DeviceExcelHelper.generateTemplateXlsx(fos);
                } else {
                    DeviceExcelHelper.exportDevicesToXlsx(targetDevices, fos);
                }
            }
            Uri contentUri = FileProvider.getUriForFile(
                    requireContext(),
                    requireContext().getPackageName() + ".fileprovider",
                    outFile
            );
            Intent shareIntent = new Intent(Intent.ACTION_SEND);
            shareIntent.setType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
            shareIntent.putExtra(Intent.EXTRA_STREAM, contentUri);
            shareIntent.putExtra(Intent.EXTRA_SUBJECT, getString(isTemplate ? R.string.share_tpl_subject : R.string.share_xlsx_subject));
            shareIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(shareIntent, getString(isTemplate ? R.string.share_tpl_chooser : R.string.share_xlsx_chooser)));
        } catch (Exception e) {
            Toast.makeText(getContext(), getString(R.string.share_failed_toast, e.getMessage()), Toast.LENGTH_LONG).show();
        }
    }

    private void readBackupFromUri(Uri uri) {
        try (InputStream is = requireContext().getContentResolver().openInputStream(uri)) {
            if (is == null) {
                throw new java.io.IOException(getString(R.string.cannot_read_file));
            }
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) != -1) {
                baos.write(buf, 0, n);
            }
            byte[] raw = baos.toByteArray();

            List<DeviceInfo> parsed;
            if (raw.length >= 2 && raw[0] == 'P' && raw[1] == 'K') {
                // .xlsx ZIP format
                DeviceExcelHelper.ImportResult res = DeviceExcelHelper.importFromStream(new ByteArrayInputStream(raw));
                parsed = res.devices;
            } else {
                String text = new String(raw, StandardCharsets.UTF_8).trim();
                if (text.startsWith("\uFEFF")) {
                    text = text.substring(1).trim();
                }
                if (text.startsWith("[") || text.startsWith("{")) {
                    parsed = deviceManager.parseDevicesJson(text);
                } else {
                    // .csv tabular format
                    DeviceExcelHelper.ImportResult res = DeviceExcelHelper.importFromStream(new ByteArrayInputStream(raw));
                    parsed = res.devices;
                }
            }

            if (parsed == null || parsed.isEmpty()) {
                Toast.makeText(getContext(), R.string.no_valid_devices_in_file, Toast.LENGTH_LONG).show();
                return;
            }

            showImportModeDialog(parsed);
        } catch (Throwable e) {
            Toast.makeText(getContext(), getString(R.string.read_import_failed, e.getMessage()), Toast.LENGTH_LONG).show();
        }
    }

    private void showImportModeDialog(List<DeviceInfo> newDevices) {
        new AlertDialog.Builder(requireContext())
                .setTitle(R.string.import_mode_title)
                .setMessage(getString(R.string.import_mode_msg, newDevices.size()))
                .setPositiveButton(R.string.import_mode_merge, (dialog, which) -> executeImport(newDevices, false))
                .setNeutralButton(R.string.import_mode_overwrite, (dialog, which) -> executeImport(newDevices, true))
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void executeImport(List<DeviceInfo> newDevices, boolean overwriteAll) {
        try {
            int count = deviceManager.importDevices(newDevices, overwriteAll);
            loadDevices();
            Toast.makeText(getContext(), getString(R.string.import_success_toast, count), Toast.LENGTH_LONG).show();
        } catch (Throwable e) {
            Toast.makeText(getContext(), getString(R.string.import_failed_toast, e.getMessage()), Toast.LENGTH_LONG).show();
        }
    }

    private void loadDevices() {
        deviceList.clear();
        deviceList.addAll(deviceManager.getDevices());
        adapter.notifyDataSetChanged();
    }

    private void showAddDeviceDialog() {
        new DeviceEditDialog(requireContext(), null, device -> {
            deviceManager.addDevice(device);
            loadDevices();
            Toast.makeText(getContext(), R.string.device_added_toast, Toast.LENGTH_SHORT).show();
        }).show();
    }

    private void showEditDeviceDialog(DeviceInfo device) {
        new DeviceEditDialog(requireContext(), device, updated -> {
            deviceManager.updateDevice(updated);
            loadDevices();
            Toast.makeText(getContext(), R.string.device_updated_toast, Toast.LENGTH_SHORT).show();
        }).show();
    }

    private void showChannelManagementDialog(DeviceInfo device) {
        new ChannelManagementDialog(requireContext(), device, updated -> {
            deviceManager.updateDevice(updated);
            deviceManager.saveDevices();
            loadDevices();
        }).show();
    }

    private void confirmDeleteDevice(DeviceInfo device) {
        new AlertDialog.Builder(requireContext())
                .setTitle(R.string.delete_device_title)
                .setMessage(getString(R.string.delete_device_msg, device.getName()))
                .setPositiveButton(R.string.delete, (dialog, which) -> {
                    deviceManager.deleteDevice(device.getDeviceId());
                    loadDevices();
                    Toast.makeText(getContext(), R.string.device_deleted_toast, Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void testConnection(DeviceInfo device) {
        ProgressDialog progressDialog = new ProgressDialog(requireContext());
        progressDialog.setMessage(getString(R.string.testing_connection_msg, device.getIp()));
        progressDialog.setCancelable(false);
        progressDialog.show();

        deviceManager.testConnection(device, (success, message, channels) -> {
            progressDialog.dismiss();
            loadDevices();
            new AlertDialog.Builder(requireContext())
                    .setTitle(success ? R.string.test_conn_success_title : R.string.test_conn_fail_title)
                    .setMessage(message)
                    .setPositiveButton(R.string.ok, null)
                    .show();
        });
    }

    private class DeviceAdapter extends RecyclerView.Adapter<DeviceAdapter.ViewHolder> {

        @NonNull
        @Override
        public ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            View view = LayoutInflater.from(parent.getContext()).inflate(R.layout.item_device, parent, false);
            return new ViewHolder(view);
        }

        @Override
        public void onBindViewHolder(@NonNull ViewHolder holder, int position) {
            DeviceInfo dev = deviceList.get(position);
            holder.tvName.setText(dev.getName() != null ? dev.getName() : dev.getIp());
            holder.tvProtocol.setText(dev.getProtocol() != null ? dev.getProtocol().getDisplayName(requireContext()) : getString(R.string.unknown_protocol));

            boolean connected = dev.isConnected();
            holder.tvStatus.setText(connected ? R.string.status_online : R.string.status_disconnected);
            holder.tvStatus.setBackgroundResource(connected ? R.drawable.bg_badge_online : R.drawable.bg_badge_offline);

            holder.tvEndpoint.setText(getString(R.string.device_endpoint_fmt, dev.getIp(), dev.getPort(), dev.getUsername()));
            int total = dev.getChannels().size();
            int enabled = dev.getEnabledChannels().size();
            holder.tvChannels.setText(getString(R.string.device_channels_fmt, total, enabled));

            holder.btnTest.setOnClickListener(v -> testConnection(dev));
            holder.btnChannels.setOnClickListener(v -> showChannelManagementDialog(dev));
            holder.btnBackup.setOnClickListener(v -> showBackupTargetOptionsDialog(Collections.singletonList(dev)));
            holder.btnEdit.setOnClickListener(v -> showEditDeviceDialog(dev));
            holder.btnDelete.setOnClickListener(v -> confirmDeleteDevice(dev));
        }

        @Override
        public int getItemCount() {
            return deviceList.size();
        }

        class ViewHolder extends RecyclerView.ViewHolder {
            TextView tvName, tvProtocol, tvStatus, tvEndpoint, tvChannels;
            Button btnTest, btnChannels, btnBackup, btnEdit, btnDelete;

            ViewHolder(@NonNull View itemView) {
                super(itemView);
                tvName = itemView.findViewById(R.id.tv_device_name);
                tvProtocol = itemView.findViewById(R.id.tv_device_protocol);
                tvStatus = itemView.findViewById(R.id.tv_device_status);
                tvEndpoint = itemView.findViewById(R.id.tv_device_endpoint);
                tvChannels = itemView.findViewById(R.id.tv_device_channels_count);
                btnTest = itemView.findViewById(R.id.btn_device_test);
                btnChannels = itemView.findViewById(R.id.btn_device_channels);
                btnBackup = itemView.findViewById(R.id.btn_device_backup);
                btnEdit = itemView.findViewById(R.id.btn_device_edit);
                btnDelete = itemView.findViewById(R.id.btn_device_delete);
            }
        }
    }
}
