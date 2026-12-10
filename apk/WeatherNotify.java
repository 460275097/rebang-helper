package com.qidu.rebang;

import android.Manifest;
import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.location.Address;
import android.location.Geocoder;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.Charset;
import java.util.Calendar;
import java.util.List;
import java.util.Locale;

/** V8.1.26 每日两条天气通知：07:30 / 18:30，定位省份，较昨天此时温度与日出日落。 */
public final class WeatherNotify {
    public static final String CHANNEL = "daily_weather";
    static final String ACTION = "com.qidu.rebang.DAILY_WEATHER";
    private static final String[] PROVINCES = {"北京","天津","河北","山西","内蒙古","辽宁","吉林","黑龙江","上海","江苏","浙江","安徽","福建","江西","山东","河南","湖北","湖南","广东","广西","海南","重庆","四川","贵州","云南","西藏","陕西","甘肃","青海","宁夏","新疆","香港","澳门","台湾"};
    // 省会/首府坐标，仅在没有定位权限或定位失败时按软件设置的省份兜底。
    private static final double[][] COORDS = {
        {39.90,116.40},{39.13,117.20},{38.04,114.51},{37.87,112.55},{40.82,111.66},
        {41.80,123.43},{43.82,125.32},{45.80,126.53},{31.23,121.47},{32.06,118.80},
        {30.27,120.15},{31.86,117.28},{26.07,119.30},{28.68,115.86},{36.65,117.12},
        {34.75,113.63},{30.59,114.31},{28.23,112.94},{23.13,113.26},{22.82,108.32},
        {20.04,110.20},{29.56,106.55},{30.57,104.07},{26.65,106.63},{25.04,102.71},
        {29.65,91.13},{34.26,108.95},{36.06,103.83},{36.62,101.78},{38.49,106.23},
        {43.83,87.62},{22.32,114.17},{22.20,113.54},{25.03,121.57}
    };

    private WeatherNotify() {}

    public static void schedule(Context ctx) {
        try {
            AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
            if (am == null) return;
            scheduleOne(ctx, am, 7, 30, 7301);
            scheduleOne(ctx, am, 18, 30, 7302);
        } catch (Throwable ignored) {}
    }

    private static void scheduleOne(Context ctx, AlarmManager am, int hour, int minute, int req) {
        Intent in = new Intent(ctx, WeatherReceiver.class).setAction(ACTION);
        PendingIntent pi = PendingIntent.getBroadcast(ctx, req, in,
            PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0));
        Calendar c = Calendar.getInstance();
        c.set(Calendar.HOUR_OF_DAY, hour); c.set(Calendar.MINUTE, minute); c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0);
        if (c.getTimeInMillis() <= System.currentTimeMillis()) c.add(Calendar.DAY_OF_YEAR, 1);
        if (Build.VERSION.SDK_INT >= 23) am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, c.getTimeInMillis(), pi);
        else am.set(AlarmManager.RTC_WAKEUP, c.getTimeInMillis(), pi);
    }

    public static void ensureChannel(Context ctx) {
        if (Build.VERSION.SDK_INT < 26) return;
        try {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            NotificationChannel ch = new NotificationChannel(CHANNEL, "每日天气", NotificationManager.IMPORTANCE_DEFAULT);
            ch.setDescription("每天早晚推送定位省份天气、温度变化和日出日落");
            if (nm != null) nm.createNotificationChannel(ch);
        } catch (Throwable ignored) {}
    }

    public static void requestPermission(android.app.Activity a) {
        try {
            ensureChannel(a);
            if (Build.VERSION.SDK_INT >= 33 && a.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                a.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 2301);
            if (Build.VERSION.SDK_INT >= 23 &&
                (a.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED &&
                 a.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED))
                a.requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION}, 2302);
            schedule(a);
        } catch (Throwable ignored) {}
    }

    static void sendWeather(Context ctx) {
        ensureChannel(ctx);
        try {
            if (Build.VERSION.SDK_INT >= 33 && ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
            double[] loc = locate(ctx);
            String province = provinceOf(ctx, loc);
            JSONObject w = fetch(loc[0], loc[1]);
            String text = province + " · 当前 " + fmt(w.getDouble("temp")) + "°C，"
                + weatherName(w.getInt("code")) + "\n较昨天此时" + compare(w.getDouble("temp"), w.getDouble("yesterday"))
                + "\n日出 " + w.getString("sunrise") + " · 日落 " + w.getString("sunset");
            notify(ctx, "🌤 " + province + "天气", text);
        } catch (Throwable ignored) {}
        finally { schedule(ctx); }
    }

    private static double[] locate(Context ctx) {
        try {
            LocationManager lm = (LocationManager) ctx.getSystemService(Context.LOCATION_SERVICE);
            if (lm != null && (ctx.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
                               ctx.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED)) {
                for (String p : new String[]{LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER}) {
                    try {
                        if (Build.VERSION.SDK_INT >= 30) {
                            final java.util.concurrent.atomic.AtomicReference<Location> got = new java.util.concurrent.atomic.AtomicReference<Location>();
                            final java.util.concurrent.CountDownLatch done = new java.util.concurrent.CountDownLatch(1);
                            lm.getCurrentLocation(p, null, ctx.getMainExecutor(), new java.util.function.Consumer<Location>() {
                                @Override public void accept(Location l) { if (l != null) got.set(l); done.countDown(); }
                            });
                            done.await(8, java.util.concurrent.TimeUnit.SECONDS);
                            Location l = got.get();
                            if (l != null) return new double[]{l.getLatitude(), l.getLongitude()};
                        } else {
                            Location l = lm.getLastKnownLocation(p);
                            if (l != null && System.currentTimeMillis() - l.getTime() < 12 * 3600 * 1000L) return new double[]{l.getLatitude(), l.getLongitude()};
                        }
                    } catch (Throwable ignored) {}
                }
            }
        } catch (Throwable ignored) {}
        return fallback(ctx);
    }

    private static double[] fallback(Context ctx) {
        SharedPreferences sp = ctx.getSharedPreferences("rb", Context.MODE_PRIVATE);
        String r = sp.getString("region", "");
        for (int i = 0; i < PROVINCES.length; i++) if (r.contains(PROVINCES[i])) return COORDS[i];
        return COORDS[0];
    }

    private static String provinceOf(Context ctx, double[] loc) {
        try {
            List<Address> list = new Geocoder(ctx, Locale.CHINA).getFromLocation(loc[0], loc[1], 1);
            if (list != null && !list.isEmpty()) {
                String p = list.get(0).getAdminArea();
                if (p != null && !p.isEmpty()) return p.replace("省", "").replace("市", "").replace("壮族自治区", "").replace("回族自治区", "").replace("维吾尔自治区", "").replace("自治区", "");
            }
        } catch (Throwable ignored) {}
        for (int i = 0; i < PROVINCES.length; i++) if (Math.abs(loc[0] - COORDS[i][0]) < .2 && Math.abs(loc[1] - COORDS[i][1]) < .2) return PROVINCES[i];
        return "本地";
    }

    private static JSONObject fetch(double lat, double lon) throws Exception {
        String u = "https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon
            + "&current=temperature_2m,weather_code&hourly=temperature_2m&daily=sunrise,sunset"
            + "&timezone=auto&past_days=1&forecast_days=1";
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setConnectTimeout(10000); c.setReadTimeout(12000); c.setRequestProperty("User-Agent", "Rebang/8.1.26");
        try {
            if (c.getResponseCode() != 200) throw new Exception("weather HTTP " + c.getResponseCode());
            InputStream in = c.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096]; int n;
            while ((n = in.read(buf)) >= 0) out.write(buf, 0, n);
            in.close();
            JSONObject root = new JSONObject(new String(out.toByteArray(), Charset.forName("UTF-8")));
            JSONObject cur = root.getJSONObject("current");
            JSONArray times = root.getJSONObject("hourly").getJSONArray("time");
            JSONArray vals = root.getJSONObject("hourly").getJSONArray("temperature_2m");
            String currentTime = cur.getString("time");
            double now = cur.getDouble("temperature_2m"), yesterday = now;
            String shortTime = currentTime.length() >= 16 ? currentTime.substring(11, 16) : "12:00";
            for (int i = 0; i < times.length(); i++) {
                String t = times.optString(i);
                if (t.endsWith("T" + shortTime) && !t.startsWith(currentTime.substring(0, 10))) { yesterday = vals.optDouble(i, now); break; }
            }
            JSONObject daily = root.getJSONObject("daily");
            int di = 0;
            JSONArray dates = daily.getJSONArray("time");
            for (int i = 0; i < dates.length(); i++) if (currentTime.startsWith(dates.optString(i))) { di = i; break; }
            JSONObject o = new JSONObject();
            o.put("temp", now); o.put("yesterday", yesterday); o.put("code", cur.getInt("weather_code"));
            o.put("sunrise", daily.getJSONArray("sunrise").getString(di).substring(11, 16));
            o.put("sunset", daily.getJSONArray("sunset").getString(di).substring(11, 16));
            return o;
        } finally { c.disconnect(); }
    }

    private static String fmt(double v) { return String.format(Locale.CHINA, "%.0f", v); }
    private static String compare(double now, double yesterday) {
        double d = now - yesterday;
        if (Math.abs(d) < .5) return "基本持平";
        return (d > 0 ? "高 " : "低 ") + fmt(Math.abs(d)) + " 度";
    }
    private static String weatherName(int c) {
        if (c == 0) return "晴"; if (c <= 3) return "多云"; if (c <= 48) return "雾";
        if (c <= 57) return "毛毛雨"; if (c <= 67) return "雨"; if (c <= 77) return "雪";
        if (c <= 82) return "阵雨"; if (c <= 86) return "阵雪"; if (c >= 95) return "雷雨";
        return "多云";
    }

    @SuppressWarnings("deprecation")
    private static void notify(Context ctx, String title, String text) {
        Intent in = new Intent(ctx, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(ctx, 7300, in,
            PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0));
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(ctx, CHANNEL) : new Notification.Builder(ctx);
        b.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(title).setContentText(text)
            .setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true).setContentIntent(pi);
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) nm.notify(7300, b.build());
    }
}
