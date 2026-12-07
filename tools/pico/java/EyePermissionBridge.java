package io.github.jms1717.p4pw;
import android.app.Activity;
import android.content.pm.PackageManager;

/** NativeActivity owns XR. Permission dialogs are posted to the Android UI thread. */
public final class EyePermissionBridge {
    private EyePermissionBridge() {}
    private static native boolean foreground(long generation, boolean eye);

    public static void request(Activity activity, long generation) {
        post(activity, generation, true, "com.picovr.permission.EYE_TRACKING", 0x5044);
    }

    public static void requestMicrophone(Activity activity, long generation) {
        post(activity, generation, false, "android.permission.RECORD_AUDIO", 0x5045);
    }

    private static void post(Activity activity, long generation, boolean eye, String permission, int code) {
        activity.runOnUiThread(() -> {
            // A queued runnable may outlive the Activity that requested it.
            if (foreground(generation, eye) && !activity.isFinishing() && !activity.isDestroyed()
                    && activity.hasWindowFocus()
                    && activity.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{permission}, code);
            }
        });
    }
}
