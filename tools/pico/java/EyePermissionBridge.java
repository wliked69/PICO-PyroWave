package io.github.jms1717.p4pw;
import android.app.Activity;
import android.content.pm.PackageManager;

/** NativeActivity stays the XR entry point. Only the Android UI thread opens the system dialog. */
public final class EyePermissionBridge {
    private EyePermissionBridge() {}
    private static native boolean foreground();
    public static void request(Activity activity) {
        activity.runOnUiThread(() -> {
            String permission = "com.picovr.permission.EYE_TRACKING";
            if (foreground() && !activity.isFinishing() && !activity.isDestroyed()
                    && activity.hasWindowFocus()
                    && activity.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{permission}, 0x5044);
            }
        });
    }
}
