package com.weviewcam.client.ui.view;

import android.content.Context;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.util.AttributeSet;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;

import com.hikvision.netsdk.HCNetSDK;
import com.weviewcam.client.R;
import com.weviewcam.client.core.model.ChannelInfo;

public class SurveillanceSurfaceView extends FrameLayout implements SurfaceHolder.Callback {

    public enum AspectRatioMode {
        RATIO_16_9("16:9", 16.0f / 9.0f),
        RATIO_4_3("4:3", 4.0f / 3.0f);

        private final String label;
        private final float ratio;

        AspectRatioMode(String label, float ratio) {
            this.label = label;
            this.ratio = ratio;
        }

        public String getLabel() { return label; }
        public float getRatio() { return ratio; }
    }

    private AspectRatioMode aspectRatioMode = AspectRatioMode.RATIO_16_9;

    public interface OnViewportClickListener {
        void onViewportClicked(SurveillanceSurfaceView viewport);
        void onViewportDoubleClicked(SurveillanceSurfaceView viewport);
        default void onViewportLongClicked(SurveillanceSurfaceView viewport) {}
    }

    private SurfaceView surfaceView;
    private Surface surface;
    private boolean isSurfaceReady = false;

    private View borderView;
    private TextView tvTitle;
    private TextView tvStatus;
    private TextView tvStats;

    private int viewportIndex = -1;
    private ChannelInfo channelInfo;
    private int playHandle = -1;
    private boolean isSelected = false;

    private OnViewportClickListener clickListener;
    private GestureDetector gestureDetector;

    public SurveillanceSurfaceView(@NonNull Context context) {
        super(context);
        init(context);
    }

    public SurveillanceSurfaceView(@NonNull Context context, @Nullable AttributeSet attrs) {
        super(context, attrs);
        init(context);
    }

    public SurveillanceSurfaceView(@NonNull Context context, @Nullable AttributeSet attrs, int defStyleAttr) {
        super(context, attrs, defStyleAttr);
        init(context);
    }

    private void init(Context context) {
        setBackgroundColor(Color.BLACK);
        setClickable(true);
        setFocusable(true);

        surfaceView = new SurfaceView(context);
        surfaceView.getHolder().addCallback(this);
        surfaceView.getHolder().setFormat(PixelFormat.TRANSLUCENT);
        surfaceView.setZOrderMediaOverlay(true);
        surfaceView.setClickable(false);
        surfaceView.setFocusable(false);
        LayoutParams surfaceLp = new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT);
        addView(surfaceView, surfaceLp);

        // Border overlay (Border only, transparent inside)
        borderView = new View(context);
        borderView.setBackgroundResource(R.drawable.bg_viewport_normal);
        borderView.setClickable(false);
        borderView.setFocusable(false);
        addView(borderView, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));

        // Top OSD Header
        FrameLayout osdLayout = new FrameLayout(context);
        osdLayout.setPadding(16, 12, 16, 12);
        osdLayout.setBackgroundColor(Color.parseColor("#80000000"));
        osdLayout.setClickable(false);
        osdLayout.setFocusable(false);

        tvTitle = new TextView(context);
        tvTitle.setTextColor(Color.WHITE);
        tvTitle.setTextSize(13f);
        tvTitle.setText(R.string.surface_no_channel);
        LayoutParams titleLp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        osdLayout.addView(tvTitle, titleLp);

        tvStatus = new TextView(context);
        tvStatus.setTextColor(Color.parseColor("#8b949e"));
        tvStatus.setTextSize(12f);
        tvStatus.setText(R.string.surface_idle);
        LayoutParams statusLp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        statusLp.gravity = android.view.Gravity.END;
        osdLayout.addView(tvStatus, statusLp);

        addView(osdLayout, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));

        // Bottom-right Stream Stats OSD (FPS & Bitrate)
        tvStats = new TextView(context);
        tvStats.setTextColor(Color.parseColor("#E6EDF3"));
        tvStats.setTextSize(11f);
        tvStats.setPadding(12, 4, 12, 4);
        tvStats.setBackgroundColor(Color.parseColor("#99000000"));
        tvStats.setVisibility(View.GONE);
        tvStats.setClickable(false);
        tvStats.setFocusable(false);
        LayoutParams statsLp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        statsLp.gravity = android.view.Gravity.BOTTOM | android.view.Gravity.END;
        statsLp.setMargins(8, 8, 8, 8);
        addView(tvStats, statsLp);

        gestureDetector = new GestureDetector(context, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onDown(MotionEvent e) {
                return true; // Return true to ensure UP and subsequent gesture events are delivered
            }

            @Override
            public boolean onSingleTapUp(MotionEvent e) {
                if (clickListener != null) {
                    clickListener.onViewportClicked(SurveillanceSurfaceView.this);
                }
                return true;
            }

            @Override
            public boolean onDoubleTap(MotionEvent e) {
                if (clickListener != null) {
                    clickListener.onViewportDoubleClicked(SurveillanceSurfaceView.this);
                }
                return true;
            }

            @Override
            public void onLongPress(MotionEvent e) {
                if (clickListener != null) {
                    clickListener.onViewportLongClicked(SurveillanceSurfaceView.this);
                }
            }
        });

        setOnClickListener(v -> {
            if (clickListener != null) {
                clickListener.onViewportClicked(SurveillanceSurfaceView.this);
            }
        });
    }

    @Override
    public boolean onInterceptTouchEvent(MotionEvent ev) {
        return true;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (gestureDetector != null && gestureDetector.onTouchEvent(event)) {
            return true;
        }
        return super.onTouchEvent(event);
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        int containerWidth = getMeasuredWidth();
        int containerHeight = getMeasuredHeight();

        if (containerWidth <= 0 || containerHeight <= 0 || surfaceView == null) {
            return;
        }

        int targetWidth = containerWidth;
        int targetHeight = containerHeight;

        if (aspectRatioMode != null && aspectRatioMode.getRatio() > 0) {
            float desiredRatio = aspectRatioMode.getRatio();
            float containerRatio = (float) containerWidth / containerHeight;

            if (containerRatio > desiredRatio) {
                // Container is wider than desired ratio -> fit height, pillarbox left/right
                targetHeight = containerHeight;
                targetWidth = Math.round(containerHeight * desiredRatio);
            } else {
                // Container is taller than desired ratio -> fit width, letterbox top/bottom
                targetWidth = containerWidth;
                targetHeight = Math.round(containerWidth / desiredRatio);
            }
        }

        int childWidthSpec = MeasureSpec.makeMeasureSpec(targetWidth, MeasureSpec.EXACTLY);
        int childHeightSpec = MeasureSpec.makeMeasureSpec(targetHeight, MeasureSpec.EXACTLY);
        surfaceView.measure(childWidthSpec, childHeightSpec);
    }

    @Override
    protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
        super.onLayout(changed, left, top, right, bottom);

        if (surfaceView != null) {
            int containerWidth = right - left;
            int containerHeight = bottom - top;
            int surfaceWidth = surfaceView.getMeasuredWidth();
            int surfaceHeight = surfaceView.getMeasuredHeight();

            int l = (containerWidth - surfaceWidth) / 2;
            int t = (containerHeight - surfaceHeight) / 2;
            int r = l + surfaceWidth;
            int b = t + surfaceHeight;
            surfaceView.layout(l, t, r, b);
        }
    }

    public void setAspectRatioMode(AspectRatioMode mode) {
        if (mode == null) mode = AspectRatioMode.RATIO_16_9;
        if (this.aspectRatioMode != mode) {
            this.aspectRatioMode = mode;
            requestLayout();
            invalidate();
        }
    }

    public AspectRatioMode getAspectRatioMode() {
        return aspectRatioMode;
    }

    public void setOnViewportClickListener(OnViewportClickListener listener) {
        this.clickListener = listener;
    }

    public void setViewportIndex(int index) {
        this.viewportIndex = index;
        updateOsdText();
    }

    public int getViewportIndex() {
        return viewportIndex;
    }

    public void setSelectedViewport(boolean selected) {
        this.isSelected = selected;
        borderView.setBackgroundResource(selected ? R.drawable.bg_viewport_selected : R.drawable.bg_viewport_normal);
    }

    public boolean isSelectedViewport() {
        return isSelected;
    }

    public void setChannelInfo(ChannelInfo info) {
        this.channelInfo = info;
        setStreamStats(null, null);
        updateOsdText();
    }

    public ChannelInfo getChannelInfo() {
        return channelInfo;
    }

    public void setPlayHandle(int handle) {
        this.playHandle = handle;
        if (handle < 0) {
            setStreamStats(null, null);
        }
        updateOsdText();
    }

    public void setStreamStats(Double fps, Double bitrateKbps) {
        if (tvStats == null) return;
        StringBuilder sb = new StringBuilder();
        if (fps != null && fps > 0) {
            sb.append(fps >= 1.0 ? String.format(java.util.Locale.US, "%.0f fps", fps) : String.format(java.util.Locale.US, "%.1f fps", fps));
        }
        if (bitrateKbps != null && bitrateKbps >= 0) {
            if (sb.length() > 0) sb.append(" | ");
            if (bitrateKbps >= 1024.0) {
                sb.append(String.format(java.util.Locale.US, "%.2f Mbps", bitrateKbps / 1024.0));
            } else {
                sb.append(String.format(java.util.Locale.US, "%.0f kbps", bitrateKbps));
            }
        }
        if (sb.length() > 0) {
            tvStats.setText(sb.toString());
            tvStats.setVisibility(View.VISIBLE);
        } else {
            tvStats.setText("");
            tvStats.setVisibility(View.GONE);
        }
    }

    private void updateOsdText() {
        if (tvTitle == null || tvStatus == null) return;
        String prefix = (viewportIndex >= 0) ? getContext().getString(R.string.surface_vp_prefix, viewportIndex + 1) : "";
        if (channelInfo != null) {
            String onlineStr = " [" + getContext().getString(channelInfo.isOnline() ? R.string.status_online : R.string.status_offline) + "]";
            tvTitle.setText(prefix + channelInfo.getName() + onlineStr);
            if (playHandle >= 0) {
                tvStatus.setText(R.string.surface_playing);
                tvStatus.setTextColor(ContextCompat.getColor(getContext(), R.color.status_green));
            } else {
                tvStatus.setText(channelInfo.isOnline() ? R.string.surface_online_ready : R.string.status_offline);
                tvStatus.setTextColor(ContextCompat.getColor(getContext(), R.color.text_secondary));
            }
        } else {
            tvTitle.setText(prefix + getContext().getString(R.string.surface_unassigned));
            tvStatus.setText(R.string.surface_idle);
            tvStatus.setTextColor(ContextCompat.getColor(getContext(), R.color.text_secondary));
        }
    }

    public int getPlayHandle() {
        return playHandle;
    }

    public Surface getSurface() {
        return surface;
    }

    public SurfaceHolder getHolder() {
        return surfaceView != null ? surfaceView.getHolder() : null;
    }

    public boolean isSurfaceReady() {
        return isSurfaceReady && surface != null && surface.isValid();
    }

    @Override
    public void surfaceCreated(@NonNull SurfaceHolder holder) {
        this.surface = holder.getSurface();
        this.isSurfaceReady = true;
        if (playHandle >= 0) {
            try {
                HCNetSDK.getInstance().NET_DVR_RealPlaySurfaceChanged(playHandle, 0, holder);
                HCNetSDK.getInstance().NET_DVR_PlayBackSurfaceChanged(playHandle, 0, holder);
            } catch (Throwable ignored) {}
        }
    }

    @Override
    public void surfaceChanged(@NonNull SurfaceHolder holder, int format, int width, int height) {
        this.surface = holder.getSurface();
        this.isSurfaceReady = true;
        if (playHandle >= 0) {
            try {
                HCNetSDK.getInstance().NET_DVR_RealPlaySurfaceChanged(playHandle, 0, holder);
                HCNetSDK.getInstance().NET_DVR_PlayBackSurfaceChanged(playHandle, 0, holder);
            } catch (Throwable ignored) {}
        }
    }

    @Override
    public void surfaceDestroyed(@NonNull SurfaceHolder holder) {
        if (playHandle >= 0) {
            try {
                HCNetSDK.getInstance().NET_DVR_RealPlaySurfaceChanged(playHandle, 0, null);
            } catch (Throwable ignored) {}
        }
        this.isSurfaceReady = false;
        this.surface = null;
    }
}
