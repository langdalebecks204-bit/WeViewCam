package com.weviewcam.client.core.util;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.appcompat.app.AppCompatDelegate;
import androidx.core.os.LocaleListCompat;

import com.weviewcam.client.R;

import java.util.Locale;

/**
 * Runtime language switcher backed by AndroidX AppCompatDelegate.
 * Supports "auto" (follow system), "zh" (Simplified Chinese), and "en" (English).
 */
public final class LocaleManager {

    public static final String MODE_AUTO = "auto";
    public static final String MODE_ZH = "zh";
    public static final String MODE_EN = "en";

    private static final String PREFS_NAME = "weviewcam_prefs";
    private static final String KEY_LANGUAGE_MODE = "app_language_mode";

    private LocaleManager() {}

    public static String getLanguageMode(Context context) {
        LocaleListCompat appLocales = AppCompatDelegate.getApplicationLocales();
        if (!appLocales.isEmpty()) {
            String tags = appLocales.toLanguageTags().toLowerCase(Locale.ROOT);
            if (tags.startsWith("en")) return MODE_EN;
            if (tags.startsWith("zh")) return MODE_ZH;
        }
        if (context != null) {
            SharedPreferences prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            String saved = prefs.getString(KEY_LANGUAGE_MODE, MODE_AUTO);
            if (MODE_EN.equals(saved) || MODE_ZH.equals(saved)) {
                return saved;
            }
        }
        return MODE_AUTO;
    }

    public static void setLanguageMode(Context context, String mode) {
        String normalized = normalizeMode(mode);
        if (context != null) {
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                    .edit()
                    .putString(KEY_LANGUAGE_MODE, normalized)
                    .apply();
        }
        LocaleListCompat locales;
        if (MODE_EN.equals(normalized)) {
            locales = LocaleListCompat.forLanguageTags("en");
        } else if (MODE_ZH.equals(normalized)) {
            locales = LocaleListCompat.forLanguageTags("zh-CN");
        } else {
            locales = LocaleListCompat.getEmptyLocaleList();
        }
        AppCompatDelegate.setApplicationLocales(locales);
    }

    public static boolean isEnglish(Context context) {
        String mode = getLanguageMode(context);
        if (MODE_EN.equals(mode)) return true;
        if (MODE_ZH.equals(mode)) return false;
        Locale sys = (context != null)
                ? context.getResources().getConfiguration().getLocales().get(0)
                : Locale.getDefault();
        return sys != null && !"zh".equalsIgnoreCase(sys.getLanguage());
    }

    public static String getDefaultChannelName(Context context, int channelNo) {
        if (context != null) {
            return context.getString(R.string.default_channel_name, channelNo);
        }
        return "Channel " + channelNo;
    }

    private static String normalizeMode(String mode) {
        if (MODE_EN.equals(mode)) return MODE_EN;
        if (MODE_ZH.equals(mode)) return MODE_ZH;
        return MODE_AUTO;
    }
}
