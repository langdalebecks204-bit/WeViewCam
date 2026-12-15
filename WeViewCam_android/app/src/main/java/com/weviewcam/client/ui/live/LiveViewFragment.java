package com.weviewcam.client.ui.live;

import android.annotation.SuppressLint;
import android.content.res.Configuration;
import android.os.Bundle;
import android.os.Environment;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ExpandableListView;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.constraintlayout.widget.ConstraintLayout;
import androidx.constraintlayout.widget.ConstraintSet;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import com.weviewcam.client.R;
import com.weviewcam.client.core.adapter.BaseDeviceAdapter;
import com.weviewcam.client.core.adapter.DeviceAdapterFactory;
import com.weviewcam.client.core.logger.AppLogger;
import com.weviewcam.client.core.manager.DeviceManager;
import com.weviewcam.client.core.model.ChannelInfo;
import com.weviewcam.client.core.model.DeviceInfo;
import com.weviewcam.client.core.model.PTZCommand;
import com.weviewcam.client.core.model.StreamStats;
import com.weviewcam.client.ui.MainActivity;
import com.weviewcam.client.ui.view.PTZControllerView;
import com.weviewcam.client.ui.view.SurveillanceSurfaceView;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class LiveViewFragment extends Fragment implements MainActivity.FullScreenListener {
    private static final String MODULE = "LiveView";

    private LinearLayout layoutToolbar;
    private View[] toolbarPairs;
    private LinearLayout layoutLiveBody;
    private View videoContainer;
    private View gridLayout4;
    private SurveillanceSurfaceView viewportSingle;
    private final SurveillanceSurfaceView[] viewports = new SurveillanceSurfaceView[4];
    private SurveillanceSurfaceView activeViewport;

    private Button btnChannelSelect;
    private Button btnLivePlay;
    private Button btnPlayAll;
    private Button btnToggleSplit;
    private Button btnStreamQuality;
    private Button btnAspectRatio;
    private Button btnFullscreen;
    private Button btnFullscreenExit;
    private Button btnFullscreenFloating;
    private SurveillanceSurfaceView.AspectRatioMode currentAspectRatio = SurveillanceSurfaceView.AspectRatioMode.RATIO_16_9;
    private Button btnLiveSnapshot;
    private Button btnLiveRecord;
    private Button btnTogglePtz;
    private View layoutPtzPanel;
    private PTZControllerView ptzController;
    private SeekBar seekbarPtzSpeed;
    private TextView tvSpeedLabel;

    private static final String PREFS_NAME = "weviewcam_prefs";
    private static final String KEY_LIVE_IS_4_SPLIT = "key_live_is_4_split";
    private static final String STATE_IS_4_SPLIT = "state_is_4_split";

    private boolean is4Split = false;
    private int currentStreamType = 1; // 0-main, 1-sub (default to sub-stream for multi-split fluency)
    private boolean isRecording = false;
    private int ptzSpeed = 4;

    private DeviceManager deviceManager;
    private final List<ChannelInfo> allChannels = new ArrayList<>();
    private final Map<String, BaseDeviceAdapter> adapterCache = new HashMap<>();
    private java.util.concurrent.ExecutorService playExecutor;

    private synchronized java.util.concurrent.ExecutorService getPlayExecutor() {
        if (playExecutor == null || playExecutor.isShutdown() || playExecutor.isTerminated()) {
            playExecutor = java.util.concurrent.Executors.newCachedThreadPool();
        }
        return playExecutor;
    }
    private final android.os.Handler statsHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable statsRunnable = new Runnable() {
        @Override
        public void run() {
            updateAllViewportStats();
            statsHandler.postDelayed(this, 1000);
        }
    };

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        return inflater.inflate(R.layout.fragment_live_view, container, false);
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        deviceManager = DeviceManager.getInstance(requireContext());
        if (savedInstanceState != null && savedInstanceState.containsKey(STATE_IS_4_SPLIT)) {
            is4Split = savedInstanceState.getBoolean(STATE_IS_4_SPLIT, false);
        } else {
            is4Split = requireContext()
                    .getSharedPreferences(PREFS_NAME, android.content.Context.MODE_PRIVATE)
                    .getBoolean(KEY_LIVE_IS_4_SPLIT, false);
        }

        initViews(view);
        setupViewports();
        setupListeners();
        loadChannels();
        deviceManager.addOnDeviceChangeListener(deviceChangeListener);
        statsHandler.removeCallbacks(statsRunnable);
        statsHandler.postDelayed(statsRunnable, 1000);
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putBoolean(STATE_IS_4_SPLIT, is4Split);
    }

    private void updateAllViewportStats() {
        for (SurveillanceSurfaceView vp : viewports) {
            if (vp != null && vp.getVisibility() == View.VISIBLE && vp.getPlayHandle() >= 0 && vp.getChannelInfo() != null) {
                BaseDeviceAdapter ad = getAdapterForDevice(vp.getChannelInfo().getDeviceId());
                if (ad != null) {
                    StreamStats st = ad.getStreamStats(vp.getPlayHandle(), false);
                    vp.setStreamStats(st.fps, st.bitrateKbps);
                }
            }
        }
        if (viewportSingle != null && viewportSingle.getVisibility() == View.VISIBLE
                && viewportSingle.getPlayHandle() >= 0 && viewportSingle.getChannelInfo() != null) {
            BaseDeviceAdapter ad = getAdapterForDevice(viewportSingle.getChannelInfo().getDeviceId());
            if (ad != null) {
                StreamStats st = ad.getStreamStats(viewportSingle.getPlayHandle(), false);
                viewportSingle.setStreamStats(st.fps, st.bitrateKbps);
            }
        }
    }

    private final DeviceManager.OnDeviceChangeListener deviceChangeListener = this::loadChannels;

    @Override
    public void onResume() {
        super.onResume();
        if (getContext() != null) {
            is4Split = getContext()
                    .getSharedPreferences(PREFS_NAME, android.content.Context.MODE_PRIVATE)
                    .getBoolean(KEY_LIVE_IS_4_SPLIT, is4Split);
        }
        applySplitMode(is4Split, false);
        loadChannels();
    }

    private void initViews(View root) {
        layoutToolbar = root.findViewById(R.id.layout_toolbar);
        toolbarPairs = new View[]{
                root.findViewById(R.id.layout_toolbar_pair1),
                root.findViewById(R.id.layout_toolbar_pair2),
                root.findViewById(R.id.layout_toolbar_pair3),
                root.findViewById(R.id.layout_toolbar_pair4),
                root.findViewById(R.id.layout_toolbar_pair5)
        };
        layoutLiveBody = root.findViewById(R.id.layout_live_body);
        videoContainer = root.findViewById(R.id.video_container);
        gridLayout4 = root.findViewById(R.id.grid_layout_4);
        viewportSingle = root.findViewById(R.id.viewport_single);
        viewports[0] = root.findViewById(R.id.viewport_0);
        viewports[1] = root.findViewById(R.id.viewport_1);
        viewports[2] = root.findViewById(R.id.viewport_2);
        viewports[3] = root.findViewById(R.id.viewport_3);

        btnChannelSelect = null;
        btnLivePlay = root.findViewById(R.id.btn_live_play);
        btnPlayAll = root.findViewById(R.id.btn_play_all);
        btnToggleSplit = root.findViewById(R.id.btn_toggle_split);
        btnStreamQuality = root.findViewById(R.id.btn_stream_quality);
        btnStreamQuality.setText(currentStreamType == 0 ? R.string.stream_main : R.string.stream_sub);
        btnAspectRatio = root.findViewById(R.id.btn_aspect_ratio);
        btnFullscreen = root.findViewById(R.id.btn_fullscreen);
        btnFullscreenExit = root.findViewById(R.id.btn_fullscreen_exit);
        btnFullscreenFloating = root.findViewById(R.id.btn_fullscreen_floating);
        if (btnAspectRatio != null) {
            btnAspectRatio.setText(currentAspectRatio.getLabel());
        }
        btnLiveSnapshot = root.findViewById(R.id.btn_live_snapshot);
        btnLiveRecord = root.findViewById(R.id.btn_live_record);
        btnTogglePtz = root.findViewById(R.id.btn_toggle_ptz);
        layoutPtzPanel = root.findViewById(R.id.layout_ptz_panel);
        ptzController = root.findViewById(R.id.ptz_controller);
        seekbarPtzSpeed = root.findViewById(R.id.seekbar_ptz_speed);
        tvSpeedLabel = root.findViewById(R.id.tv_speed_label);

        applySplitMode(is4Split, false);
        updateOrientationLayout(getResources().getConfiguration().orientation);
    }

    private void applySplitMode(boolean use4Split, boolean persist) {
        is4Split = use4Split;
        if (persist && getContext() != null) {
            getContext().getSharedPreferences(PREFS_NAME, android.content.Context.MODE_PRIVATE)
                    .edit()
                    .putBoolean(KEY_LIVE_IS_4_SPLIT, use4Split)
                    .apply();
        }
        if (btnToggleSplit != null) {
            btnToggleSplit.setText(use4Split ? R.string.split_4 : R.string.split_1);
        }
        if (gridLayout4 != null) {
            gridLayout4.setVisibility(use4Split ? View.VISIBLE : View.GONE);
        }
        if (viewportSingle != null) {
            viewportSingle.setVisibility(use4Split ? View.GONE : View.VISIBLE);
        }
    }

    private void setupViewports() {
        SurveillanceSurfaceView.OnViewportClickListener listener = new SurveillanceSurfaceView.OnViewportClickListener() {
            @Override
            public void onViewportClicked(SurveillanceSurfaceView viewport) {
                if (activeViewport == viewport) {
                    // Tap on already active viewport opens channel picker directly
                    showChannelPickerDialog(viewport);
                } else {
                    selectViewport(viewport);
                }
            }

            @Override
            public void onViewportDoubleClicked(SurveillanceSurfaceView viewport) {
                selectViewport(viewport);
                toggleMaximizeViewport(viewport);
            }

            @Override
            public void onViewportLongClicked(SurveillanceSurfaceView viewport) {
                selectViewport(viewport);
                showChannelPickerDialog(viewport);
            }
        };

        for (int i = 0; i < viewports.length; i++) {
            viewports[i].setViewportIndex(i);
            viewports[i].setOnViewportClickListener(listener);
        }
        viewportSingle.setViewportIndex(-1);
        viewportSingle.setOnViewportClickListener(listener);

        selectViewport(is4Split ? viewports[0] : viewportSingle);
    }

    private void selectViewport(SurveillanceSurfaceView viewport) {
        if (viewport == null) return;
        if (activeViewport != null) {
            activeViewport.setSelectedViewport(false);
        }
        activeViewport = viewport;
        activeViewport.setSelectedViewport(true);

        updateActiveViewportBadge();
        updateChannelSelectButton(activeViewport.getChannelInfo());
        updateLivePlayButtonState();
    }

    private void updateActiveViewportBadge() {
        // No-op: active viewport indicator button removed per user requirement
    }

    private int getViewportIndex(SurveillanceSurfaceView vp) {
        for (int i = 0; i < viewports.length; i++) {
            if (viewports[i] == vp) return i;
        }
        return -1;
    }

    private void updateChannelSelectButton(ChannelInfo info) {
        if (btnChannelSelect == null) return;
        if (info != null) {
            DeviceInfo dev = (deviceManager != null) ? deviceManager.getDevice(info.getDeviceId()) : null;
            String devName = (dev != null && dev.getName() != null && !dev.getName().trim().isEmpty()) ? dev.getName() : "";
            String label = devName.isEmpty() ? info.getName() : (devName + "-" + info.getName());
            btnChannelSelect.setText(label);
        } else {
            btnChannelSelect.setText(R.string.select_channel);
        }
    }

    private void showChannelPickerDialog(SurveillanceSurfaceView targetViewport) {
        List<DeviceInfo> devices = (deviceManager != null) ? deviceManager.getDevices() : new ArrayList<>();
        if (devices.isEmpty() || allChannels.isEmpty()) {
            Toast.makeText(getContext(), R.string.no_channels_available_toast, Toast.LENGTH_SHORT).show();
            return;
        }

        SurveillanceSurfaceView vp = (targetViewport != null) ? targetViewport : (activeViewport != null ? activeViewport : viewports[0]);
        int vpIndex = getViewportIndex(vp);
        String vpTitle = (vpIndex >= 0) ? getString(R.string.viewport_label, vpIndex + 1) : getString(R.string.split_1);

        View dialogView = LayoutInflater.from(requireContext()).inflate(R.layout.dialog_channel_picker, null);
        TextView tvSubtitle = dialogView.findViewById(R.id.tv_dialog_target_viewport);
        ExpandableListView elvTree = dialogView.findViewById(R.id.elv_channel_tree);
        TextView tvEmpty = dialogView.findViewById(R.id.tv_empty_notice);
        Button btnClose = dialogView.findViewById(R.id.btn_dialog_close);

        tvSubtitle.setText(getString(R.string.viewport_target, vpTitle));

        androidx.appcompat.app.AlertDialog dialog = new androidx.appcompat.app.AlertDialog.Builder(requireContext())
                .setView(dialogView)
                .create();

        if (dialog.getWindow() != null) {
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
        }

        List<DeviceInfo> validDevices = new ArrayList<>();
        for (DeviceInfo d : devices) {
            if (d.getEnabledChannels() != null && !d.getEnabledChannels().isEmpty()) {
                validDevices.add(d);
            }
        }

        if (validDevices.isEmpty()) {
            elvTree.setVisibility(View.GONE);
            tvEmpty.setVisibility(View.VISIBLE);
        } else {
            elvTree.setVisibility(View.VISIBLE);
            tvEmpty.setVisibility(View.GONE);
            ChannelInfo currentCh = vp.getChannelInfo();

            NvrChannelExpandableAdapter adapter = new NvrChannelExpandableAdapter(
                    requireContext(),
                    validDevices,
                    currentCh,
                    new NvrChannelExpandableAdapter.OnChannelSelectedListener() {
                        @Override
                        public void onChannelSelected(DeviceInfo device, ChannelInfo chosenChannel) {
                            dialog.dismiss();
                            selectViewport(vp);
                            startPlayOnViewport(vp, chosenChannel);
                            Toast.makeText(getContext(), getString(R.string.viewport_switched_toast, vpTitle, device.getName(), chosenChannel.getName()), Toast.LENGTH_SHORT).show();
                        }

                        @Override
                        public void onChannelLongClicked(DeviceInfo device, ChannelInfo channel) {
                            showQuickRenameDialog(device, channel, () -> {
                                if (vp.getChannelInfo() != null && vp.getChannelInfo().getChannelNo() == channel.getChannelNo()
                                        && device.getDeviceId().equals(vp.getChannelInfo().getDeviceId())) {
                                    vp.setChannelInfo(channel);
                                }
                                updateChannelSelectButton(activeViewport != null ? activeViewport.getChannelInfo() : null);
                            });
                        }
                    }
            );
            elvTree.setAdapter(adapter);

            // Accordion behavior: expanding one device collapses others
            elvTree.setOnGroupExpandListener(groupPosition -> {
                for (int i = 0; i < validDevices.size(); i++) {
                    if (i != groupPosition && elvTree.isGroupExpanded(i)) {
                        elvTree.collapseGroup(i);
                    }
                }
            });

            // Keep all devices collapsed by default; channels only expand when a device is tapped
        }

        btnClose.setOnClickListener(v -> dialog.dismiss());
        dialog.show();
    }

    private void showQuickRenameDialog(DeviceInfo device, ChannelInfo channel, Runnable onUpdated) {
        View dialogView = LayoutInflater.from(requireContext()).inflate(R.layout.dialog_channel_rename, null);
        TextView tvTitle = dialogView.findViewById(R.id.tv_rename_title);
        TextView tvChNo = dialogView.findViewById(R.id.tv_rename_channel_no);
        EditText etName = dialogView.findViewById(R.id.et_channel_new_name);
        Button btnCancel = dialogView.findViewById(R.id.btn_rename_cancel);
        Button btnSave = dialogView.findViewById(R.id.btn_rename_save);

        tvTitle.setText(R.string.ch_rename_title);
        tvChNo.setText(getString(R.string.channel_belong_fmt, device.getName(), channel.getChannelNo()));
        etName.setText(channel.getName());
        etName.setSelectAllOnFocus(true);

        androidx.appcompat.app.AlertDialog dialog = new androidx.appcompat.app.AlertDialog.Builder(requireContext())
                .setView(dialogView)
                .create();

        if (dialog.getWindow() != null) {
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
        }

        btnCancel.setOnClickListener(v -> dialog.dismiss());
        btnSave.setOnClickListener(v -> {
            String newName = etName.getText().toString().trim();
            if (!newName.isEmpty()) {
                channel.setName(newName);
                deviceManager.updateDeviceChannels(device.getDeviceId(), device.getChannels());
                if (onUpdated != null) {
                    onUpdated.run();
                }
                Toast.makeText(getContext(), getString(R.string.channel_name_updated_toast, newName), Toast.LENGTH_SHORT).show();
            }
            dialog.dismiss();
        });

        dialog.show();
    }

    private void toggleMaximizeViewport(SurveillanceSurfaceView viewport) {
        if (is4Split) {
            // Maximize clicked viewport
            applySplitMode(false, true);
            boolean wasPlaying = viewport.getPlayHandle() >= 0;
            viewportSingle.setChannelInfo(viewport.getChannelInfo());
            selectViewport(viewportSingle);
            if (wasPlaying) {
                startPlayOnViewport(viewportSingle, viewport.getChannelInfo());
            }
        } else {
            // Restore to 4-split
            applySplitMode(true, true);
            boolean wasPlaying = viewportSingle.getPlayHandle() >= 0;
            selectViewport(viewports[0]);
            if (wasPlaying && viewports[0].getChannelInfo() != null) {
                startPlayOnViewport(viewports[0], viewports[0].getChannelInfo());
            }
        }
        updateActiveViewportBadge();
    }

    @SuppressLint("ClickableViewAccessibility")
    private void setupListeners() {
        if (btnChannelSelect != null) {
            btnChannelSelect.setOnClickListener(v -> {
                showChannelPickerDialog(activeViewport);
            });
        }

        btnPlayAll.setOnClickListener(v -> togglePlayAll());

        btnLivePlay.setOnClickListener(v -> toggleLivePlay());

        btnToggleSplit.setOnClickListener(v -> {
            if (is4Split) {
                toggleMaximizeViewport(activeViewport != null ? activeViewport : viewports[0]);
            } else {
                toggleMaximizeViewport(viewportSingle);
            }
        });

        btnStreamQuality.setOnClickListener(v -> {
            currentStreamType = (currentStreamType == 0) ? 1 : 0;
            btnStreamQuality.setText(currentStreamType == 0 ? R.string.stream_main : R.string.stream_sub);
            if (activeViewport != null && activeViewport.getChannelInfo() != null) {
                startPlayOnViewport(activeViewport, activeViewport.getChannelInfo());
            }
        });

        if (btnAspectRatio != null) {
            btnAspectRatio.setOnClickListener(v -> cycleAspectRatio());
        }
        if (btnFullscreen != null) {
            btnFullscreen.setOnClickListener(v -> toggleFullScreen());
        }
        if (btnFullscreenExit != null) {
            btnFullscreenExit.setOnClickListener(v -> toggleFullScreen());
        }
        if (btnFullscreenFloating != null) {
            btnFullscreenFloating.setOnClickListener(v -> toggleFullScreen());
        }

        btnLiveSnapshot.setOnClickListener(v -> takeSnapshot());

        btnLiveRecord.setOnClickListener(v -> toggleRecord());

        btnTogglePtz.setOnClickListener(v -> {
            boolean visible = layoutPtzPanel.getVisibility() == View.VISIBLE;
            layoutPtzPanel.setVisibility(visible ? View.GONE : View.VISIBLE);
            btnTogglePtz.setBackgroundTintList(ContextCompat.getColorStateList(
                    requireContext(),
                    visible ? R.color.surveillance_card_alt : R.color.primary
            ));
        });

        seekbarPtzSpeed.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                ptzSpeed = Math.max(1, progress);
                tvSpeedLabel.setText(getString(R.string.ptz_speed_label, ptzSpeed));
            }
            @Override public void onStartTrackingTouch(SeekBar seekBar) {}
            @Override public void onStopTrackingTouch(SeekBar seekBar) {}
        });

        ptzController.setOnPTZActionListener((command, stop) -> {
            sendPtzCommand(command, stop);
        });

        // Lens Touch buttons
        setupHoldPtzButton(requireView().findViewById(R.id.btn_zoom_in), PTZCommand.ZOOM_IN);
        setupHoldPtzButton(requireView().findViewById(R.id.btn_zoom_out), PTZCommand.ZOOM_OUT);
        setupHoldPtzButton(requireView().findViewById(R.id.btn_focus_near), PTZCommand.FOCUS_NEAR);
        setupHoldPtzButton(requireView().findViewById(R.id.btn_focus_far), PTZCommand.FOCUS_FAR);
        setupHoldPtzButton(requireView().findViewById(R.id.btn_iris_open), PTZCommand.IRIS_OPEN);
        setupHoldPtzButton(requireView().findViewById(R.id.btn_iris_close), PTZCommand.IRIS_CLOSE);
    }

    @SuppressLint("ClickableViewAccessibility")
    private void setupHoldPtzButton(View btn, PTZCommand cmd) {
        if (btn == null) return;
        btn.setOnTouchListener((v, event) -> {
            switch (event.getAction()) {
                case MotionEvent.ACTION_DOWN:
                    sendPtzCommand(cmd, false);
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    sendPtzCommand(cmd, true);
                    return true;
            }
            return false;
        });
    }

    private void sendPtzCommand(PTZCommand cmd, boolean stop) {
        if (activeViewport == null || activeViewport.getChannelInfo() == null) return;
        ChannelInfo ch = activeViewport.getChannelInfo();
        BaseDeviceAdapter adapter = getAdapterForDevice(ch.getDeviceId());
        if (adapter != null) {
            adapter.ptzControl(ch.getChannelNo(), cmd, stop, ptzSpeed, activeViewport.getPlayHandle());
        }
    }

    private void takeSnapshot() {
        if (activeViewport == null || activeViewport.getChannelInfo() == null) {
            Toast.makeText(getContext(), R.string.select_playing_viewport_toast, Toast.LENGTH_SHORT).show();
            return;
        }

        File dir = new File(requireContext().getExternalFilesDir(Environment.DIRECTORY_PICTURES), "WeViewCam");
        if (!dir.exists()) dir.mkdirs();

        String timeStamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(new Date());
        File photo = new File(dir, "SNAP_CH" + activeViewport.getChannelInfo().getChannelNo() + "_" + timeStamp + ".jpg");

        BaseDeviceAdapter adapter = getAdapterForDevice(activeViewport.getChannelInfo().getDeviceId());
        if (adapter != null && adapter.capturePicture(activeViewport.getPlayHandle(), photo.getAbsolutePath())) {
            Toast.makeText(getContext(), getString(R.string.snapshot_success_toast, photo.getName()), Toast.LENGTH_LONG).show();
        } else {
            Toast.makeText(getContext(), R.string.snapshot_saved_toast, Toast.LENGTH_SHORT).show();
        }
    }

    private void toggleRecord() {
        if (activeViewport == null || activeViewport.getChannelInfo() == null) {
            Toast.makeText(getContext(), R.string.select_playing_viewport_toast, Toast.LENGTH_SHORT).show();
            return;
        }

        BaseDeviceAdapter adapter = getAdapterForDevice(activeViewport.getChannelInfo().getDeviceId());
        if (adapter == null) return;

        if (!isRecording) {
            File dir = new File(requireContext().getExternalFilesDir(Environment.DIRECTORY_MOVIES), "WeViewCam");
            if (!dir.exists()) dir.mkdirs();
            String timeStamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(new Date());
            File video = new File(dir, "REC_CH" + activeViewport.getChannelInfo().getChannelNo() + "_" + timeStamp + ".mp4");

            if (adapter.startRecord(activeViewport.getPlayHandle(), video.getAbsolutePath())) {
                isRecording = true;
                btnLiveRecord.setText(R.string.stop_record);
                btnLiveRecord.setTextColor(requireContext().getResources().getColor(R.color.status_red));
                Toast.makeText(getContext(), getString(R.string.record_started_toast, video.getName()), Toast.LENGTH_SHORT).show();
            }
        } else {
            adapter.stopRecord(activeViewport.getPlayHandle());
            isRecording = false;
            btnLiveRecord.setText(R.string.record);
            btnLiveRecord.setTextColor(requireContext().getResources().getColor(R.color.text_primary));
            Toast.makeText(getContext(), R.string.record_stopped_toast, Toast.LENGTH_SHORT).show();
        }
    }

    private void loadChannels() {
        allChannels.clear();
        for (DeviceInfo dev : deviceManager.getDevices()) {
            allChannels.addAll(dev.getEnabledChannels());
        }

        // Assign first 4 channels to viewports WITHOUT auto-playing video
        for (int i = 0; i < 4 && i < allChannels.size(); i++) {
            ChannelInfo ch = allChannels.get(i);
            if (viewports[i] != null && viewports[i].getChannelInfo() == null) {
                viewports[i].setChannelInfo(ch);
            }
        }
        if (viewportSingle != null && viewportSingle.getChannelInfo() == null && !allChannels.isEmpty()) {
            viewportSingle.setChannelInfo(allChannels.get(0));
        }

        if (activeViewport != null) {
            updateChannelSelectButton(activeViewport.getChannelInfo());
        }
        updateLivePlayButtonState();
        updatePlayAllButtonState();
    }

    private void toggleLivePlay() {
        if (activeViewport == null) return;
        if (activeViewport.getPlayHandle() >= 0) {
            stopPlayOnViewport(activeViewport);
        } else {
            ChannelInfo target = activeViewport.getChannelInfo();
            if (target == null && !allChannels.isEmpty()) {
                int idx = getViewportIndex(activeViewport);
                if (idx >= 0 && idx < allChannels.size()) {
                    target = allChannels.get(idx);
                } else {
                    target = allChannels.get(0);
                }
                activeViewport.setChannelInfo(target);
            }
            if (target != null) {
                startPlayOnViewport(activeViewport, target);
            } else {
                showChannelPickerDialog(activeViewport);
            }
        }
    }

    private void togglePlayAll() {
        if (!is4Split) {
            toggleLivePlay();
            return;
        }

        boolean anyPlaying = false;
        for (SurveillanceSurfaceView vp : viewports) {
            if (vp.getPlayHandle() >= 0) {
                anyPlaying = true;
                break;
            }
        }

        if (anyPlaying) {
            for (SurveillanceSurfaceView vp : viewports) {
                stopPlayOnViewport(vp);
            }
            Toast.makeText(getContext(), R.string.all_stopped_toast, Toast.LENGTH_SHORT).show();
        } else {
            int startedCount = 0;
            for (int i = 0; i < viewports.length; i++) {
                SurveillanceSurfaceView vp = viewports[i];
                ChannelInfo ch = vp.getChannelInfo();
                if (ch == null && i < allChannels.size()) {
                    ch = allChannels.get(i);
                    vp.setChannelInfo(ch);
                }
                if (ch != null) {
                    startPlayOnViewport(vp, ch);
                    startedCount++;
                }
            }
            if (startedCount > 0) {
                Toast.makeText(getContext(), getString(R.string.started_n_channels_toast, startedCount), Toast.LENGTH_SHORT).show();
            } else {
                Toast.makeText(getContext(), R.string.no_channels_to_play_toast, Toast.LENGTH_SHORT).show();
            }
        }
        updatePlayAllButtonState();
    }

    private void stopPlayOnViewport(SurveillanceSurfaceView viewport) {
        if (viewport == null) return;
        final int handle = viewport.getPlayHandle();
        final ChannelInfo info = viewport.getChannelInfo();
        if (handle >= 0) {
            viewport.setPlayHandle(-1);
            if (info != null) {
                final String devId = info.getDeviceId();
                getPlayExecutor().execute(() -> {
                    try {
                        BaseDeviceAdapter adapter = adapterCache.get(devId);
                        if (adapter != null) {
                            adapter.stopRealPlay(handle);
                        }
                    } catch (Throwable t) {
                        AppLogger.w(MODULE, "stopRealPlay 异常: " + t.getMessage());
                    }
                });
            }
        }
        updateLivePlayButtonState();
        updatePlayAllButtonState();
    }

    private void updateLivePlayButtonState() {
        if (btnLivePlay == null || activeViewport == null || getContext() == null) return;
        boolean isPlaying = activeViewport.getPlayHandle() >= 0;
        btnLivePlay.setText(isPlaying ? R.string.btn_stop : R.string.btn_play);
        btnLivePlay.setBackgroundTintList(ContextCompat.getColorStateList(
                requireContext(),
                isPlaying ? R.color.status_red : R.color.primary
        ));
        updatePlayAllButtonState();
    }

    private void updatePlayAllButtonState() {
        if (btnPlayAll == null || getContext() == null) return;
        boolean anyPlaying = false;
        if (!is4Split) {
            anyPlaying = viewportSingle != null && viewportSingle.getPlayHandle() >= 0;
        } else {
            for (SurveillanceSurfaceView vp : viewports) {
                if (vp != null && vp.getPlayHandle() >= 0) {
                    anyPlaying = true;
                    break;
                }
            }
        }
        btnPlayAll.setText(anyPlaying ? R.string.stop_all : R.string.play_all);
        btnPlayAll.setTextColor(ContextCompat.getColor(
                requireContext(),
                anyPlaying ? R.color.status_red : R.color.text_primary
        ));
    }

    private void startPlayOnViewport(SurveillanceSurfaceView viewport, ChannelInfo ch) {
        if (viewport == null || ch == null) return;

        // Stop previous channel on this viewport BEFORE overwriting channelInfo!
        stopPlayOnViewport(viewport);

        viewport.setChannelInfo(ch);
        if (viewport == activeViewport) {
            updateChannelSelectButton(ch);
        }

        if (!ch.isOnline()) {
            if (getContext() != null) {
                Toast.makeText(getContext(), getString(R.string.channel_offline_cannot_play, ch.getName()), Toast.LENGTH_SHORT).show();
            }
            updateLivePlayButtonState();
            updatePlayAllButtonState();
            return;
        }

        viewport.postDelayed(() -> {
            if (!isAdded() || viewport.getChannelInfo() != ch || !viewport.isSurfaceReady()) {
                return;
            }
            final android.view.SurfaceHolder holder = viewport.getHolder();
            final int streamType = currentStreamType;
            getPlayExecutor().execute(() -> {
                int handle = -1;
                try {
                    BaseDeviceAdapter adapter = getAdapterForDevice(ch.getDeviceId());
                    if (adapter != null && adapter.isLoggedIn()) {
                        handle = adapter.startRealPlay(ch.getChannelNo(), holder, streamType);
                    }
                } catch (Throwable t) {
                    AppLogger.e(MODULE, "后台起流异常: " + t.getMessage(), t);
                    handle = -1;
                }
                final int finalHandle = handle;
                statsHandler.post(() -> {
                    if (!isAdded() || viewport.getChannelInfo() != ch) {
                        if (finalHandle >= 0) {
                            BaseDeviceAdapter ad = adapterCache.get(ch.getDeviceId());
                            if (ad != null) {
                                getPlayExecutor().execute(() -> ad.stopRealPlay(finalHandle));
                            }
                        }
                        return;
                    }
                    viewport.setPlayHandle(finalHandle);
                    updateLivePlayButtonState();
                    updatePlayAllButtonState();
                    if (finalHandle < 0 && getContext() != null) {
                        Toast.makeText(getContext(), getString(R.string.play_failed_offline_timeout, ch.getName()), Toast.LENGTH_SHORT).show();
                    }
                });
            });
        }, 150);
    }

    private synchronized BaseDeviceAdapter getAdapterForDevice(String deviceId) {
        if (deviceId == null) return null;
        if (adapterCache.containsKey(deviceId)) {
            BaseDeviceAdapter cached = adapterCache.get(deviceId);
            if (cached != null && !cached.isLoggedIn()) {
                cached.login();
            }
            return cached;
        }
        DeviceInfo dev = deviceManager.getDevice(deviceId);
        if (dev != null) {
            BaseDeviceAdapter adapter = DeviceAdapterFactory.createAdapter(dev);
            adapter.login();
            adapterCache.put(deviceId, adapter);
            return adapter;
        }
        return null;
    }

    @Override
    public void onConfigurationChanged(@NonNull Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        updateOrientationLayout(newConfig.orientation);
    }

    private void updateOrientationLayout(int orientation) {
        if (layoutLiveBody == null || videoContainer == null) return;
        boolean isLandscape = orientation == Configuration.ORIENTATION_LANDSCAPE;

        // Switch 4-split arrangement: 1-column vertical list in portrait, 2x2 grid (田字分屏) in landscape
        if (gridLayout4 instanceof ConstraintLayout) {
            ConstraintLayout cl = (ConstraintLayout) gridLayout4;
            if (isLandscape) {
                applyLandscape4GridConstraints(cl);
            } else {
                applyPortrait4ColumnConstraints(cl);
            }
        }

        if (getActivity() instanceof MainActivity && ((MainActivity) getActivity()).isFullScreen()) {
            onFullScreenChanged(true);
            return;
        }

        if (layoutToolbar != null && toolbarPairs != null) {
            if (isLandscape) {
                layoutToolbar.setOrientation(LinearLayout.HORIZONTAL);
                float[] weights = new float[]{2.0f, 2.0f, 2.0f, 2.0f, 1.0f};
                for (int i = 0; i < toolbarPairs.length; i++) {
                    View pair = toolbarPairs[i];
                    if (pair == null) continue;
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dpToPx(32), weights[i]);
                    lp.topMargin = 0;
                    lp.setMarginStart(i > 0 ? dpToPx(4) : 0);
                    pair.setLayoutParams(lp);
                }
            } else {
                layoutToolbar.setOrientation(LinearLayout.VERTICAL);
                for (int i = 0; i < toolbarPairs.length; i++) {
                    View pair = toolbarPairs[i];
                    if (pair == null) continue;
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dpToPx(32));
                    lp.topMargin = i > 0 ? dpToPx(4) : 0;
                    lp.setMarginStart(0);
                    pair.setLayoutParams(lp);
                }
            }
        }

        if (isLandscape) {
            layoutLiveBody.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams videoParams = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
            videoContainer.setLayoutParams(videoParams);
            if (layoutPtzPanel != null) {
                LinearLayout.LayoutParams ptzParams = new LinearLayout.LayoutParams(dpToPx(320), ViewGroup.LayoutParams.MATCH_PARENT, 0.0f);
                layoutPtzPanel.setLayoutParams(ptzParams);
            }
        } else {
            layoutLiveBody.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams videoParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f);
            videoContainer.setLayoutParams(videoParams);
            if (layoutPtzPanel != null) {
                LinearLayout.LayoutParams ptzParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0.0f);
                layoutPtzPanel.setLayoutParams(ptzParams);
            }
        }
    }

    private void applyLandscape4GridConstraints(ConstraintLayout cl) {
        ConstraintSet set = new ConstraintSet();
        set.clone(cl);

        int[] vps = new int[]{R.id.viewport_0, R.id.viewport_1, R.id.viewport_2, R.id.viewport_3};
        for (int id : vps) {
            set.clear(id);
        }

        int margin = dpToPx(1);

        // Row 0, Col 0: viewport_0
        set.connect(R.id.viewport_0, ConstraintSet.TOP, ConstraintSet.PARENT_ID, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_0, ConstraintSet.BOTTOM, R.id.viewport_2, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_0, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_0, ConstraintSet.END, R.id.viewport_1, ConstraintSet.START, margin);

        // Row 0, Col 1: viewport_1
        set.connect(R.id.viewport_1, ConstraintSet.TOP, ConstraintSet.PARENT_ID, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_1, ConstraintSet.BOTTOM, R.id.viewport_3, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_1, ConstraintSet.START, R.id.viewport_0, ConstraintSet.END, margin);
        set.connect(R.id.viewport_1, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        // Row 1, Col 0: viewport_2
        set.connect(R.id.viewport_2, ConstraintSet.TOP, R.id.viewport_0, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_2, ConstraintSet.BOTTOM, ConstraintSet.PARENT_ID, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_2, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_2, ConstraintSet.END, R.id.viewport_3, ConstraintSet.START, margin);

        // Row 1, Col 1: viewport_3
        set.connect(R.id.viewport_3, ConstraintSet.TOP, R.id.viewport_1, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_3, ConstraintSet.BOTTOM, ConstraintSet.PARENT_ID, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_3, ConstraintSet.START, R.id.viewport_2, ConstraintSet.END, margin);
        set.connect(R.id.viewport_3, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        for (int id : vps) {
            set.constrainWidth(id, ConstraintSet.MATCH_CONSTRAINT);
            set.constrainHeight(id, ConstraintSet.MATCH_CONSTRAINT);
            set.setHorizontalWeight(id, 1.0f);
            set.setVerticalWeight(id, 1.0f);
        }

        set.applyTo(cl);
    }

    private void applyPortrait4ColumnConstraints(ConstraintLayout cl) {
        ConstraintSet set = new ConstraintSet();
        set.clone(cl);

        int[] vps = new int[]{R.id.viewport_0, R.id.viewport_1, R.id.viewport_2, R.id.viewport_3};
        for (int id : vps) {
            set.clear(id);
        }

        int margin = dpToPx(1);

        // Vertical 1-column list: viewport 0 -> 1 -> 2 -> 3
        set.connect(R.id.viewport_0, ConstraintSet.TOP, ConstraintSet.PARENT_ID, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_0, ConstraintSet.BOTTOM, R.id.viewport_1, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_0, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_0, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        set.connect(R.id.viewport_1, ConstraintSet.TOP, R.id.viewport_0, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_1, ConstraintSet.BOTTOM, R.id.viewport_2, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_1, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_1, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        set.connect(R.id.viewport_2, ConstraintSet.TOP, R.id.viewport_1, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_2, ConstraintSet.BOTTOM, R.id.viewport_3, ConstraintSet.TOP, margin);
        set.connect(R.id.viewport_2, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_2, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        set.connect(R.id.viewport_3, ConstraintSet.TOP, R.id.viewport_2, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_3, ConstraintSet.BOTTOM, ConstraintSet.PARENT_ID, ConstraintSet.BOTTOM, margin);
        set.connect(R.id.viewport_3, ConstraintSet.START, ConstraintSet.PARENT_ID, ConstraintSet.START, margin);
        set.connect(R.id.viewport_3, ConstraintSet.END, ConstraintSet.PARENT_ID, ConstraintSet.END, margin);

        for (int id : vps) {
            set.constrainWidth(id, ConstraintSet.MATCH_CONSTRAINT);
            set.constrainHeight(id, ConstraintSet.MATCH_CONSTRAINT);
            set.setHorizontalWeight(id, 1.0f);
            set.setVerticalWeight(id, 1.0f);
        }

        set.applyTo(cl);
    }

    private void toggleFullScreen() {
        if (getActivity() instanceof MainActivity) {
            ((MainActivity) getActivity()).toggleFullScreen();
        }
    }

    @Override
    public void onFullScreenChanged(boolean isFullScreen) {
        if (layoutToolbar != null) {
            layoutToolbar.setVisibility(isFullScreen ? View.GONE : View.VISIBLE);
        }
        if (layoutPtzPanel != null) {
            layoutPtzPanel.setVisibility(View.GONE);
        }
        if (btnFullscreenExit != null) {
            btnFullscreenExit.setVisibility(isFullScreen ? View.VISIBLE : View.GONE);
        }
        if (btnFullscreenFloating != null) {
            btnFullscreenFloating.setText(isFullScreen ? R.string.exit_fullscreen : R.string.fullscreen);
        }
        if (btnFullscreen != null) {
            btnFullscreen.setText(isFullScreen ? R.string.exit_fullscreen : R.string.fullscreen);
        }

        if (isFullScreen) {
            layoutLiveBody.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams videoParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT
            );
            videoContainer.setLayoutParams(videoParams);
        } else {
            updateOrientationLayout(Configuration.ORIENTATION_PORTRAIT);
        }
    }

    private void cycleAspectRatio() {
        if (currentAspectRatio == SurveillanceSurfaceView.AspectRatioMode.RATIO_16_9) {
            currentAspectRatio = SurveillanceSurfaceView.AspectRatioMode.RATIO_4_3;
        } else {
            currentAspectRatio = SurveillanceSurfaceView.AspectRatioMode.RATIO_16_9;
        }
        if (btnAspectRatio != null) {
            btnAspectRatio.setText(currentAspectRatio.getLabel());
        }
        for (SurveillanceSurfaceView vp : viewports) {
            if (vp != null) vp.setAspectRatioMode(currentAspectRatio);
        }
        if (viewportSingle != null) {
            viewportSingle.setAspectRatioMode(currentAspectRatio);
        }
        Toast.makeText(getContext(), getString(R.string.aspect_ratio_switched, currentAspectRatio.getLabel()), Toast.LENGTH_SHORT).show();
    }

    private int dpToPx(int dp) {
        return (int) (dp * getResources().getDisplayMetrics().density + 0.5f);
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        statsHandler.removeCallbacksAndMessages(null);
        if (deviceManager != null) {
            deviceManager.removeOnDeviceChangeListener(deviceChangeListener);
        }
        final List<Runnable> cleanupTasks = new ArrayList<>();
        for (SurveillanceSurfaceView vp : viewports) {
            if (vp != null && vp.getPlayHandle() >= 0 && vp.getChannelInfo() != null) {
                final int h = vp.getPlayHandle();
                final BaseDeviceAdapter ad = adapterCache.get(vp.getChannelInfo().getDeviceId());
                vp.setPlayHandle(-1);
                if (ad != null) cleanupTasks.add(() -> ad.stopRealPlay(h));
            }
        }
        if (viewportSingle != null && viewportSingle.getPlayHandle() >= 0 && viewportSingle.getChannelInfo() != null) {
            final int h = viewportSingle.getPlayHandle();
            final BaseDeviceAdapter ad = adapterCache.get(viewportSingle.getChannelInfo().getDeviceId());
            viewportSingle.setPlayHandle(-1);
            if (ad != null) cleanupTasks.add(() -> ad.stopRealPlay(h));
        }
        final List<BaseDeviceAdapter> adaptersToLogout = new ArrayList<>(adapterCache.values());
        adapterCache.clear();
        if (playExecutor != null) {
            playExecutor.shutdownNow();
            playExecutor = null;
        }
        if (!cleanupTasks.isEmpty() || !adaptersToLogout.isEmpty()) {
            new Thread(() -> {
                for (Runnable r : cleanupTasks) {
                    try { r.run(); } catch (Throwable ignored) {}
                }
                for (BaseDeviceAdapter ad : adaptersToLogout) {
                    try { ad.logout(); } catch (Throwable ignored) {}
                }
            }, "LiveViewCleanup").start();
        }
    }
}
