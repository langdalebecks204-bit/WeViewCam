package com.weviewcam.client.ui.playback;

import android.app.DatePickerDialog;
import android.app.TimePickerDialog;
import android.os.Bundle;
import android.os.Environment;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ExpandableListView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import com.weviewcam.client.R;
import com.weviewcam.client.core.adapter.BaseDeviceAdapter;
import com.weviewcam.client.core.adapter.DeviceAdapterFactory;
import com.weviewcam.client.core.logger.AppLogger;
import com.weviewcam.client.core.manager.DeviceManager;
import com.weviewcam.client.core.model.ChannelInfo;
import com.weviewcam.client.core.model.DeviceInfo;
import com.weviewcam.client.core.model.PlaybackCommand;
import com.weviewcam.client.core.model.RecordSegment;
import com.weviewcam.client.core.model.StreamStats;
import com.weviewcam.client.ui.MainActivity;
import com.weviewcam.client.ui.live.NvrChannelExpandableAdapter;
import com.weviewcam.client.ui.view.SurveillanceSurfaceView;
import com.weviewcam.client.ui.view.TimelineBarView;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;

public class PlaybackFragment extends Fragment implements MainActivity.FullScreenListener {
    private static final String MODULE = "Playback";

    private View layoutPlaybackToolbar;
    private Button btnChannelSelect;
    private Button btnSelectDate;
    private Button btnSearchRecords;
    private SurveillanceSurfaceView viewportPlayback;
    private final android.os.Handler statsHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable statsRunnable = new Runnable() {
        @Override
        public void run() {
            if (viewportPlayback != null && currentAdapter != null && viewportPlayback.getPlayHandle() >= 0) {
                StreamStats st = currentAdapter.getStreamStats(viewportPlayback.getPlayHandle(), true);
                viewportPlayback.setStreamStats(st.fps, st.bitrateKbps);
            }
            statsHandler.postDelayed(this, 1000);
        }
    };
    private TextView tvPlaybackTime;
    private Button btnPickTime;
    private TimelineBarView timelineBar;
    private Button btnAspectRatio;
    private Button btnFullscreen;
    private Button btnFullscreenExit;
    private Button btnFullscreenFloating;
    private SurveillanceSurfaceView.AspectRatioMode currentAspectRatio = SurveillanceSurfaceView.AspectRatioMode.RATIO_16_9;

    private Button btnPlay;
    private Button btnStop;
    private Button btnSlow;
    private Button btnFast;
    private Button btnStep;
    private Button btnSnapshot;

    private DeviceManager deviceManager;
    private final List<ChannelInfo> allChannels = new ArrayList<>();
    private ChannelInfo selectedChannel;
    private BaseDeviceAdapter currentAdapter;

    private Calendar selectedCalendar = Calendar.getInstance();
    private final SimpleDateFormat dateFormat = new SimpleDateFormat("yyyy-MM-dd", Locale.getDefault());
    private final SimpleDateFormat fullDateFormat = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault());

    private int playbackHandle = -1;
    private boolean isPlaying = false;
    private float currentSpeed = 1.0f;
    private java.util.concurrent.ExecutorService sdkExecutor;
    private final java.util.concurrent.atomic.AtomicInteger searchSeq =
            new java.util.concurrent.atomic.AtomicInteger(0);
    private final java.util.concurrent.atomic.AtomicInteger playbackSeq =
            new java.util.concurrent.atomic.AtomicInteger(0);

    private synchronized void runOnSdkThread(Runnable task) {
        if (sdkExecutor == null || sdkExecutor.isShutdown() || sdkExecutor.isTerminated()) {
            sdkExecutor = java.util.concurrent.Executors.newSingleThreadExecutor();
        }
        sdkExecutor.execute(task);
    }

    private final DeviceManager.OnDeviceChangeListener deviceChangeListener = this::loadChannels;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        return inflater.inflate(R.layout.fragment_playback, container, false);
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        deviceManager = DeviceManager.getInstance(requireContext());
        deviceManager.addOnDeviceChangeListener(deviceChangeListener);

        initViews(view);
        setupListeners();
        loadChannels();

        // Perform initial search for default date
        searchRecords();
        statsHandler.removeCallbacks(statsRunnable);
        statsHandler.postDelayed(statsRunnable, 1000);
    }

    private void initViews(View root) {
        btnChannelSelect = root.findViewById(R.id.btn_playback_channel_select);
        btnSelectDate = root.findViewById(R.id.btn_select_date);
        btnSearchRecords = root.findViewById(R.id.btn_search_records);
        viewportPlayback = root.findViewById(R.id.viewport_playback);
        tvPlaybackTime = root.findViewById(R.id.tv_playback_time);
        btnPickTime = root.findViewById(R.id.btn_pick_time);
        timelineBar = root.findViewById(R.id.timeline_bar);

        layoutPlaybackToolbar = root.findViewById(R.id.layout_playback_toolbar);
        btnPlay = root.findViewById(R.id.btn_playback_play);
        btnStop = root.findViewById(R.id.btn_playback_stop);
        btnSlow = root.findViewById(R.id.btn_playback_slow);
        btnFast = root.findViewById(R.id.btn_playback_fast);
        btnStep = root.findViewById(R.id.btn_playback_step);
        btnSnapshot = root.findViewById(R.id.btn_playback_snapshot);
        btnAspectRatio = root.findViewById(R.id.btn_playback_aspect_ratio);
        btnFullscreen = root.findViewById(R.id.btn_playback_fullscreen);
        btnFullscreenExit = root.findViewById(R.id.btn_playback_fullscreen_exit);
        btnFullscreenFloating = root.findViewById(R.id.btn_playback_fullscreen_floating);
        if (btnAspectRatio != null) {
            btnAspectRatio.setText(currentAspectRatio.getLabel());
        }
        if (viewportPlayback != null) {
            viewportPlayback.setAspectRatioMode(currentAspectRatio);
        }

        btnSelectDate.setText(dateFormat.format(selectedCalendar.getTime()));
    }

    private void setupListeners() {
        if (btnChannelSelect != null) {
            btnChannelSelect.setOnClickListener(v -> showChannelPickerDialog());
        }
        if (viewportPlayback != null) {
            viewportPlayback.setOnClickListener(v -> showChannelPickerDialog());
        }
        btnSelectDate.setOnClickListener(v -> showDatePicker());
        if (btnPickTime != null) {
            btnPickTime.setOnClickListener(v -> showTimePicker());
        }
        if (tvPlaybackTime != null) {
            tvPlaybackTime.setOnClickListener(v -> showTimePicker());
        }
        btnSearchRecords.setOnClickListener(v -> searchRecords());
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

        // Zoom buttons
        requireView().findViewById(R.id.btn_zoom_24h).setOnClickListener(v -> timelineBar.setZoomDurationHours(24f));
        requireView().findViewById(R.id.btn_zoom_12h).setOnClickListener(v -> timelineBar.setZoomDurationHours(12f));
        requireView().findViewById(R.id.btn_zoom_4h).setOnClickListener(v -> timelineBar.setZoomDurationHours(4f));
        requireView().findViewById(R.id.btn_zoom_1h).setOnClickListener(v -> timelineBar.setZoomDurationHours(1f));

        // Timeline Scrubbing
        timelineBar.setOnTimeSelectedListener((date, isDragging) -> {
            tvPlaybackTime.setText(getString(R.string.current_position_fmt, fullDateFormat.format(date)));
            if (!isDragging) {
                // Seek or start playback at selected time
                seekToTime(date);
            }
        });

        // Playback buttons
        btnPlay.setOnClickListener(v -> togglePlayPause());
        btnStop.setOnClickListener(v -> stopPlayback());
        btnFast.setOnClickListener(v -> fastForward());
        btnSlow.setOnClickListener(v -> slowMotion());
        btnStep.setOnClickListener(v -> stepFrame());
        btnSnapshot.setOnClickListener(v -> takeSnapshot());
    }

    private void loadChannels() {
        allChannels.clear();
        for (DeviceInfo dev : deviceManager.getDevices()) {
            allChannels.addAll(dev.getEnabledChannels());
        }

        if (selectedChannel == null && !allChannels.isEmpty()) {
            selectedChannel = allChannels.get(0);
        }

        updateChannelSelectButton(selectedChannel);

        if (selectedChannel != null) {
            viewportPlayback.setChannelInfo(selectedChannel);
            updateAdapter();
        }
    }

    private void updateChannelSelectButton(ChannelInfo info) {
        if (btnChannelSelect == null) return;
        if (info != null) {
            DeviceInfo dev = (deviceManager != null) ? deviceManager.getDevice(info.getDeviceId()) : null;
            String devName = (dev != null && dev.getName() != null && !dev.getName().trim().isEmpty()) ? dev.getName() : "";
            String label = devName.isEmpty() ? info.getName() : (devName + " - " + info.getName());
            btnChannelSelect.setText(label);
        } else {
            btnChannelSelect.setText(R.string.select_channel);
        }
    }

    private void showChannelPickerDialog() {
        List<DeviceInfo> devices = (deviceManager != null) ? deviceManager.getDevices() : new ArrayList<>();
        if (devices.isEmpty() || allChannels.isEmpty()) {
            Toast.makeText(getContext(), R.string.no_channels_available_toast, Toast.LENGTH_SHORT).show();
            return;
        }

        View dialogView = LayoutInflater.from(requireContext()).inflate(R.layout.dialog_channel_picker, null);
        TextView tvSubtitle = dialogView.findViewById(R.id.tv_dialog_target_viewport);
        ExpandableListView elvTree = dialogView.findViewById(R.id.elv_channel_tree);
        TextView tvEmpty = dialogView.findViewById(R.id.tv_empty_notice);
        Button btnClose = dialogView.findViewById(R.id.btn_dialog_close);

        if (tvSubtitle != null) {
            tvSubtitle.setText(R.string.playback_target_label);
        }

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

            NvrChannelExpandableAdapter adapter = new NvrChannelExpandableAdapter(
                    requireContext(),
                    validDevices,
                    selectedChannel,
                    new NvrChannelExpandableAdapter.OnChannelSelectedListener() {
                        @Override
                        public void onChannelSelected(DeviceInfo device, ChannelInfo chosenChannel) {
                            dialog.dismiss();
                            if (selectedChannel != null && selectedChannel.getChannelNo() == chosenChannel.getChannelNo()
                                    && selectedChannel.getDeviceId() != null && selectedChannel.getDeviceId().equals(chosenChannel.getDeviceId())) {
                                return;
                            }
                            stopPlayback();
                            selectedChannel = chosenChannel;
                            updateChannelSelectButton(selectedChannel);
                            viewportPlayback.setChannelInfo(selectedChannel);
                            updateAdapter();
                            searchRecords();
                            Toast.makeText(getContext(), getString(R.string.playback_channel_selected, device.getName(), chosenChannel.getName()), Toast.LENGTH_SHORT).show();
                        }

                        @Override
                        public void onChannelLongClicked(DeviceInfo device, ChannelInfo channel) {
                        }
                    }
            );
            elvTree.setAdapter(adapter);

            // 点击某设备时展开该设备并收起其它设备
            elvTree.setOnGroupExpandListener(groupPosition -> {
                for (int i = 0; i < validDevices.size(); i++) {
                    if (i != groupPosition && elvTree.isGroupExpanded(i)) {
                        elvTree.collapseGroup(i);
                    }
                }
            });

            // 默认展开当前选中通道所在的设备
            if (selectedChannel != null) {
                for (int i = 0; i < validDevices.size(); i++) {
                    if (validDevices.get(i).getDeviceId() != null && validDevices.get(i).getDeviceId().equals(selectedChannel.getDeviceId())) {
                        elvTree.expandGroup(i);
                        break;
                    }
                }
            }
        }

        btnClose.setOnClickListener(v -> dialog.dismiss());
        dialog.show();
    }

    private void updateAdapter() {
        runOnSdkThread(this::updateAdapterSync);
    }

    private synchronized void updateAdapterSync() {
        if (selectedChannel == null) return;
        if (currentAdapter != null) {
            currentAdapter.stopPlayback(playbackHandle);
            currentAdapter.logout();
        }
        DeviceInfo dev = deviceManager.getDevice(selectedChannel.getDeviceId());
        if (dev != null) {
            currentAdapter = DeviceAdapterFactory.createAdapter(dev);
            currentAdapter.login();
        }
    }

    private void showDatePicker() {
        DatePickerDialog dlg = new DatePickerDialog(
                requireContext(),
                (view, year, month, dayOfMonth) -> {
                    selectedCalendar.set(Calendar.YEAR, year);
                    selectedCalendar.set(Calendar.MONTH, month);
                    selectedCalendar.set(Calendar.DAY_OF_MONTH, dayOfMonth);
                    btnSelectDate.setText(dateFormat.format(selectedCalendar.getTime()));
                    timelineBar.resetToDay(selectedCalendar.getTime());
                    searchRecords();
                },
                selectedCalendar.get(Calendar.YEAR),
                selectedCalendar.get(Calendar.MONTH),
                selectedCalendar.get(Calendar.DAY_OF_MONTH)
        );
        dlg.show();
    }

    private void showTimePicker() {
        Calendar cur = Calendar.getInstance();
        Date curDate = (timelineBar != null && timelineBar.getCurrentTime() != null)
                ? timelineBar.getCurrentTime()
                : selectedCalendar.getTime();
        cur.setTime(curDate);
        new TimePickerDialog(
                requireContext(),
                (view, hourOfDay, minute) -> {
                    Calendar target = (Calendar) selectedCalendar.clone();
                    target.set(Calendar.HOUR_OF_DAY, hourOfDay);
                    target.set(Calendar.MINUTE, minute);
                    target.set(Calendar.SECOND, 0);
                    target.set(Calendar.MILLISECOND, 0);
                    Date targetDate = target.getTime();
                    if (timelineBar != null) {
                        timelineBar.setCurrentTime(targetDate);
                    }
                    if (tvPlaybackTime != null) {
                        tvPlaybackTime.setText(getString(R.string.current_position_fmt, fullDateFormat.format(targetDate)));
                    }
                    seekToTime(targetDate);
                },
                cur.get(Calendar.HOUR_OF_DAY),
                cur.get(Calendar.MINUTE),
                true
        ).show();
    }

    private void searchRecords() {
        if (selectedChannel == null) return;

        final int seq = searchSeq.incrementAndGet();
        Calendar start = (Calendar) selectedCalendar.clone();
        start.set(Calendar.HOUR_OF_DAY, 0);
        start.set(Calendar.MINUTE, 0);
        start.set(Calendar.SECOND, 0);
        start.set(Calendar.MILLISECOND, 0);

        Calendar end = (Calendar) selectedCalendar.clone();
        end.set(Calendar.HOUR_OF_DAY, 23);
        end.set(Calendar.MINUTE, 59);
        end.set(Calendar.SECOND, 59);
        end.set(Calendar.MILLISECOND, 0);

        btnSearchRecords.setEnabled(false);
        btnSearchRecords.setText(R.string.searching_records);

        runOnSdkThread(() -> {
            if (seq != searchSeq.get()) return;
            if (currentAdapter == null) {
                updateAdapterSync();
            }
            List<RecordSegment> records = new ArrayList<>();
            if (currentAdapter != null) {
                records = currentAdapter.findRecords(selectedChannel.getChannelNo(), start.getTime(), end.getTime());
            }
            final List<RecordSegment> finalRecords = records;
            if (getActivity() != null) {
                getActivity().runOnUiThread(() -> {
                    if (seq != searchSeq.get()) return;
                    btnSearchRecords.setEnabled(true);
                    btnSearchRecords.setText(R.string.search_records);
                    timelineBar.setRecords(finalRecords);
                    if (finalRecords.isEmpty()) {
                        Toast.makeText(getContext(), R.string.playback_no_records_found, Toast.LENGTH_SHORT).show();
                    } else {
                        Toast.makeText(getContext(), getString(R.string.playback_records_found, finalRecords.size()), Toast.LENGTH_SHORT).show();
                    }
                });
            }
        });
    }

    private void seekToTime(Date time) {
        if (selectedChannel == null) {
            Toast.makeText(getContext(), R.string.playback_select_channel_first, Toast.LENGTH_SHORT).show();
            return;
        }
        final int seq = playbackSeq.incrementAndGet();

        Calendar endOfDay = Calendar.getInstance();
        endOfDay.setTime(time);
        endOfDay.set(Calendar.HOUR_OF_DAY, 23);
        endOfDay.set(Calendar.MINUTE, 59);
        endOfDay.set(Calendar.SECOND, 59);
        endOfDay.set(Calendar.MILLISECOND, 0);

        Runnable startTask = new Runnable() {
            int retries = 0;
            @Override
            public void run() {
                if (seq != playbackSeq.get()) return;
                if (viewportPlayback != null && viewportPlayback.isSurfaceReady()) {
                    runOnSdkThread(() -> {
                        if (seq != playbackSeq.get()) return;
                        if (currentAdapter == null) {
                            updateAdapterSync();
                        }
                        if (currentAdapter == null) return;
                        if (playbackHandle >= 0) {
                            currentAdapter.stopPlayback(playbackHandle);
                            playbackHandle = -1;
                        }
                        int handle = currentAdapter.startPlaybackByTime(
                                selectedChannel.getChannelNo(),
                                viewportPlayback.getSurface(),
                                time,
                                endOfDay.getTime()
                        );
                        if (getActivity() != null) {
                            getActivity().runOnUiThread(() -> {
                                if (seq != playbackSeq.get()) {
                                    if (handle >= 0 && currentAdapter != null) {
                                        runOnSdkThread(() -> currentAdapter.stopPlayback(handle));
                                    }
                                    return;
                                }
                                playbackHandle = handle;
                                if (playbackHandle >= 0) {
                                    isPlaying = true;
                                    btnPlay.setText(R.string.btn_pause);
                                    viewportPlayback.setPlayHandle(playbackHandle);
                                    AppLogger.i(MODULE, "回放启动成功: handle=" + playbackHandle);
                                } else {
                                    isPlaying = false;
                                    btnPlay.setText(R.string.btn_play);
                                    Toast.makeText(getContext(), R.string.playback_start_failed, Toast.LENGTH_SHORT).show();
                                    AppLogger.e(MODULE, "回放启动失败: startPlaybackByTime 返回 -1");
                                }
                            });
                        }
                    });
                } else if (retries < 8 && viewportPlayback != null) {
                    retries++;
                    viewportPlayback.postDelayed(this, 150);
                } else {
                    AppLogger.w(MODULE, "seekToTime 放弃: SurfaceView 持续未就绪");
                }
            }
        };

        if (viewportPlayback != null) {
            viewportPlayback.postDelayed(startTask, 30);
        }
    }

    private void togglePlayPause() {
        final int handle = playbackHandle;
        if (currentAdapter == null || handle < 0) {
            seekToTime(timelineBar.getCurrentTime());
            return;
        }

        final boolean targetPause = isPlaying;
        isPlaying = !targetPause;
        btnPlay.setText(isPlaying ? R.string.btn_pause : R.string.btn_play);
        runOnSdkThread(() -> {
            if (currentAdapter == null) return;
            currentAdapter.playbackControl(
                    handle,
                    targetPause ? PlaybackCommand.PAUSE : PlaybackCommand.START,
                    0
            );
        });
    }

    private void stopPlayback() {
        playbackSeq.incrementAndGet();
        final int handle = playbackHandle;
        playbackHandle = -1;
        isPlaying = false;
        if (btnPlay != null) btnPlay.setText(R.string.btn_play);
        if (viewportPlayback != null) viewportPlayback.setPlayHandle(-1);
        if (currentAdapter != null && handle >= 0) {
            runOnSdkThread(() -> {
                if (currentAdapter != null) {
                    currentAdapter.stopPlayback(handle);
                }
            });
            Toast.makeText(getContext(), R.string.playback_stopped_toast, Toast.LENGTH_SHORT).show();
        }
    }

    private void fastForward() {
        final int handle = playbackHandle;
        if (currentAdapter != null && handle >= 0) {
            currentSpeed = Math.min(16f, currentSpeed * 2f);
            final int spd = (int) currentSpeed;
            runOnSdkThread(() -> {
                if (currentAdapter != null) {
                    currentAdapter.playbackControl(handle, PlaybackCommand.FAST, spd);
                }
            });
            Toast.makeText(getContext(), getString(R.string.playback_fast_toast, spd), Toast.LENGTH_SHORT).show();
        }
    }

    private void slowMotion() {
        final int handle = playbackHandle;
        if (currentAdapter != null && handle >= 0) {
            currentSpeed = Math.max(0.25f, currentSpeed / 2f);
            runOnSdkThread(() -> {
                if (currentAdapter != null) {
                    currentAdapter.playbackControl(handle, PlaybackCommand.SLOW, 0);
                }
            });
            Toast.makeText(getContext(), R.string.playback_slow_toast, Toast.LENGTH_SHORT).show();
        }
    }

    private void stepFrame() {
        final int handle = playbackHandle;
        if (currentAdapter != null && handle >= 0) {
            isPlaying = false;
            btnPlay.setText(R.string.btn_play);
            runOnSdkThread(() -> {
                if (currentAdapter != null) {
                    currentAdapter.playbackControl(handle, PlaybackCommand.STEP_FRAME, 0);
                }
            });
        }
    }

    private void takeSnapshot() {
        final int handle = playbackHandle;
        if (currentAdapter == null || handle < 0) {
            Toast.makeText(getContext(), R.string.playback_snapshot_only_playing, Toast.LENGTH_SHORT).show();
            return;
        }
        File dir = new File(requireContext().getExternalFilesDir(Environment.DIRECTORY_PICTURES), "WeViewCam");
        if (!dir.exists()) dir.mkdirs();

        String timeStamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(new Date());
        File photo = new File(dir, "PLAYBACK_SNAP_" + timeStamp + ".jpg");
        final String path = photo.getAbsolutePath();

        runOnSdkThread(() -> {
            if (currentAdapter != null) {
                currentAdapter.capturePicture(handle, path);
            }
        });
        Toast.makeText(getContext(), R.string.playback_snapshot_saved, Toast.LENGTH_SHORT).show();
    }

    private void toggleFullScreen() {
        if (getActivity() instanceof MainActivity) {
            ((MainActivity) getActivity()).toggleFullScreen();
        }
    }

    @Override
    public void onFullScreenChanged(boolean isFullScreen) {
        if (layoutPlaybackToolbar != null) {
            layoutPlaybackToolbar.setVisibility(isFullScreen ? View.GONE : View.VISIBLE);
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
        if (viewportPlayback != null) {
            viewportPlayback.setAspectRatioMode(currentAspectRatio);
        }
        Toast.makeText(getContext(), getString(R.string.playback_aspect_ratio_toast, currentAspectRatio.getLabel()), Toast.LENGTH_SHORT).show();
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        searchSeq.incrementAndGet();
        playbackSeq.incrementAndGet();
        statsHandler.removeCallbacks(statsRunnable);
        if (deviceManager != null) {
            deviceManager.removeOnDeviceChangeListener(deviceChangeListener);
        }
        final int oldHandle = playbackHandle;
        playbackHandle = -1;
        isPlaying = false;
        final BaseDeviceAdapter adapter = currentAdapter;
        currentAdapter = null;
        final java.util.concurrent.ExecutorService oldExec;
        synchronized (this) {
            oldExec = sdkExecutor;
            sdkExecutor = null;
        }
        if (oldExec != null && !oldExec.isShutdown()) {
            oldExec.execute(() -> {
                if (adapter != null) {
                    if (oldHandle >= 0) adapter.stopPlayback(oldHandle);
                    adapter.logout();
                }
            });
            oldExec.shutdown();
        }
    }
}
