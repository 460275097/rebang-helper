package com.qidu.rebang;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** 重启后恢复每日天气闹钟。 */
public class WeatherBootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        if (Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) WeatherNotify.schedule(context);
    }
}
