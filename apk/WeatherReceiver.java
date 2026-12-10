package com.qidu.rebang;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** 每日天气闹钟接收器；网络请求放后台线程，绝不阻塞主线程。 */
public class WeatherReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        final Context app = context.getApplicationContext();
        new Thread(new Runnable() { @Override public void run() { WeatherNotify.sendWeather(app); } }, "rb-weather").start();
    }
}
