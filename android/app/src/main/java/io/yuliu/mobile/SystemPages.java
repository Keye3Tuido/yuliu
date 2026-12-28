package io.yuliu.mobile;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.PackageInfo;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.os.Process;
import android.provider.Settings;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Opens the permission screen the device actually provides.
 *
 * Vendor activities are not part of the public SDK and move between releases.
 * Every route is therefore resolved before it is launched, and routes are tried
 * from the vendor page to the Android page, app details and finally Settings.
 * The first route that opens wins, and its hint tells the user where the switch
 * lives on that screen.
 */
final class SystemPages {
    interface Launcher { boolean start(Intent intent); }
    interface Hint { void show(String text); }

    static final String OVERLAY_MANUAL = "未能打开悬浮窗设置，请手动前往：设置 → 应用 → 权限管理 / 特殊应用权限 → 悬浮窗 → 语流听写";
    static final String ACCESSIBILITY_MANUAL = "未能打开无障碍设置，请手动前往：设置 → 无障碍 → 已下载的应用 → 语流 · 直接输入";
    static final String BACKGROUND_MANUAL = "未能打开后台权限设置，请手动前往：设置 → 应用 → 权限管理 → 语流听写 → 所有权限";
    static final String BATTERY_MANUAL = "未能打开后台耗电设置，请手动前往：设置 → 电池 → 后台耗电管理 / 电池优化 → 语流听写";
    static final String AUTOSTART_MANUAL = "未能打开自启动设置，请手动前往：设置 → 应用 → 自启动 → 语流听写";

    private static final String OVERLAY_LIST = "请在打开的页面中找到「语流听写」，开启「悬浮窗」或「显示在其他应用上层」";
    private static final String OVERLAY_STANDARD = "请开启「悬浮窗 / 显示在其他应用上层」；若进入应用列表，请先找到「语流听写」";
    private static final String OVERLAY_APP = "请开启「悬浮窗」或「允许显示在其他应用的上层」";
    private static final String OVERLAY_APP_DETAILS = "请在应用信息的权限中开启「悬浮窗 / 显示在其他应用上层」";
    private static final String ACCESSIBILITY_LIST = "请在无障碍列表中找到「语流 · 直接输入」并开启（部分手机在「已下载的应用」中）";
    private static final String ACCESSIBILITY_DETAIL = "请开启「语流 · 直接输入」并在系统弹窗中点「允许」，开启后返回语流即可";
    private static final String AUTOSTART_LIST = "请在打开的页面中找到「语流听写」，允许「自启动」或「后台运行」";
    private static final String VIVO_POWER = "请点「后台耗电管理」，选择「允许后台耗电」";

    private SystemPages() {}

    static boolean overlay(Context context, Launcher launcher, Hint hint) {
        return open(overlayRoutes(context), context.getPackageManager(), launcher, hint);
    }

    static boolean accessibility(Context context, ComponentName service, Launcher launcher, Hint hint) {
        return open(accessibilityRoutes(context, service), context.getPackageManager(), launcher, hint);
    }

    /** True when the vivo permission manager exposes the per-app page with 关联启动 and 后台弹出界面. */
    static boolean hasVivoBackground(Context context) {
        return vivoPermissions(context).resolveActivity(context.getPackageManager()) != null;
    }

    /** Opens vivo's full permission page for this app; each of its switches is a separate row in our UI. */
    static boolean openVivoBackground(Context context, String switchName, Launcher launcher, Hint hint) {
        List<Route> routes = new ArrayList<>();
        add(routes, vivoPermissions(context), "请在打开的页面中开启「" + switchName + "」");
        add(routes, appDetails(context.getPackageName()), "请在应用信息中开启「" + switchName + "」");
        add(routes, new Intent(Settings.ACTION_SETTINGS), BACKGROUND_MANUAL);
        return open(routes, context.getPackageManager(), launcher, hint);
    }

    private static Intent vivoPermissions(Context context) {
        // Captured from the permission controller click handler: the page ignores
        // intents without all three extras and finishes immediately.
        return new Intent("permission.intent.action.softPermissionDetail")
                .setPackage("com.vivo.permissionmanager")
                .putExtra("packagename", context.getPackageName())
                .putExtra("uid", Process.myUid())
                .putExtra("exp_from", "a");
    }

    /** True when this vendor can expose an autostart/background screen (never used for vivo). */
    static boolean hasAutostart(Context context) {
        for (Intent intent : autostartIntents()) if (available(context, intent)) return true;
        // Vendor pages move between releases. Keep the row on known vendors so the
        // app-details / settings fallback is still reachable when no class matches.
        return knownAutostartVendor();
    }

    static boolean openAutostart(Context context, Launcher launcher, Hint hint) {
        List<Route> routes = new ArrayList<>();
        for (Intent intent : autostartIntents()) add(routes, intent, AUTOSTART_LIST);
        if (colorOs()) {
            for (ComponentName name : colorOsAutostartActivities(context)) {
                add(routes, component(name), AUTOSTART_LIST);
            }
        }
        add(routes, appDetails(context.getPackageName()), "请在应用信息的自启动或后台运行中允许语流");
        add(routes, new Intent(Settings.ACTION_SETTINGS), AUTOSTART_MANUAL);
        return open(routes, context.getPackageManager(), launcher, hint);
    }

    private static List<Intent> autostartIntents() {
        List<Intent> list = new ArrayList<>();
        list.add(component("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity"));
        list.add(component("com.huawei.systemmanager", "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"));
        list.add(component("com.huawei.systemmanager", "com.huawei.systemmanager.appcontrol.activity.StartupAppControlActivity"));
        list.add(component("com.huawei.systemmanager", "com.huawei.systemmanager.optimize.process.ProtectActivity"));
        list.add(component("com.hihonor.systemmanager", "com.hihonor.systemmanager.startupmgr.ui.StartupNormalAppListActivity"));
        list.add(component("com.hihonor.systemmanager", "com.hihonor.systemmanager.appcontrol.activity.StartupAppControlActivity"));
        list.add(component("com.hihonor.systemmanager", "com.hihonor.systemmanager.optimize.process.ProtectActivity"));
        list.add(component("com.coloros.safecenter", "com.coloros.safecenter.permission.startup.StartupAppListActivity"));
        list.add(component("com.coloros.safecenter", "com.coloros.safecenter.startupapp.StartupAppListActivity"));
        list.add(component("com.oplus.safecenter", "com.oplus.safecenter.permission.startup.StartupAppListActivity"));
        list.add(component("com.oplus.safecenter", "com.oplus.safecenter.startupapp.StartupAppListActivity"));
        list.add(component("com.oplus.safecenter", "com.oplus.safecenter.startupapp.view.StartupAppListActivity"));
        list.add(component("com.oplus.battery", "com.oplus.startupapp.view.StartupAppListActivity"));
        list.add(component("com.coloros.safe", "com.coloros.safe.permission.startup.StartupAppListActivity"));
        list.add(component("com.oppo.safe", "com.oppo.safe.permission.startup.StartupAppListActivity"));
        list.add(component("com.oneplus.security", "com.oneplus.security.chainlaunch.view.ChainLaunchAppListActivity"));
        list.add(new Intent("com.meizu.safe.security.background_manager_settings")
                .addCategory(Intent.CATEGORY_DEFAULT).setPackage("com.meizu.safe"));
        list.add(component("com.meizu.safe", "com.meizu.safe.permission.SmartBGActivity"));
        return list;
    }

    static boolean openBackgroundPower(Context context, Launcher launcher, Hint hint) {
        List<Route> routes = new ArrayList<>();
        String pkg = context.getPackageName();
        PackageManager packages = context.getPackageManager();
        CharSequence label = context.getApplicationInfo().loadLabel(packages);
        String appLabel = label == null ? "语流听写" : label.toString();
        // vivo exposes only the app battery usage page; its "后台耗电管理" entry is
        // protected by a signature permission, so one tap there is unavoidable.
        add(routes, new Intent("com.iqoo.powersaving.PowerUsageSummaryActivity.search")
                .setPackage("com.iqoo.powersaving")
                .putExtra("package_name", pkg), VIVO_POWER);
        add(routes, component("com.miui.powerkeeper", "com.miui.powerkeeper.ui.HiddenAppsConfigActivity")
                .putExtra("package_name", pkg).putExtra("package_label", appLabel),
                "请将语流的省电策略设为「无限制」");
        add(routes, component("com.oplus.battery", "com.oplus.powermanager.fuelgaue.PowerControlActivity"),
                "请允许语流在后台运行");
        add(routes, component("com.coloros.oppoguardelf", "com.coloros.powermanager.fuelgaue.PowerUsageModelActivity"),
                "请允许语流在后台运行");
        add(routes, component("com.samsung.android.lool", "com.samsung.android.sm.battery.ui.usage.CheckableAppListActivity"),
                "请在列表中找到「语流听写」并允许后台运行");
        add(routes, component("com.samsung.android.lool", "com.samsung.android.sm.battery.ui.BatteryActivity"),
                "请在电池设置中允许语流后台运行");
        add(routes, component("com.samsung.android.lool", "com.samsung.android.sm.ui.battery.BatteryActivity"),
                "请在电池设置中允许语流后台运行");
        add(routes, component("com.samsung.android.sm", "com.samsung.android.sm.ui.battery.BatteryActivity"),
                "请在电池设置中允许语流后台运行");
        Uri uri = Uri.fromParts("package", pkg, null);
        add(routes, new Intent("android.settings.VIEW_ADVANCED_POWER_USAGE_DETAIL", uri),
                "请在电池使用情况中允许语流后台运行");
        PowerManager power = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        boolean ignoring = power != null && power.isIgnoringBatteryOptimizations(pkg);
        if (!ignoring || hyperOs()) {
            add(routes, new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, uri), null);
        }
        add(routes, new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS),
                "请在列表中找到「语流听写」，允许后台运行 / 不优化电池");
        add(routes, appDetails(pkg), "请在应用信息的电池设置中允许语流后台运行");
        add(routes, new Intent(Settings.ACTION_SETTINGS), BATTERY_MANUAL);
        return open(routes, context.getPackageManager(), launcher, hint);
    }

    private static boolean open(List<Route> routes, PackageManager packages, Launcher launcher, Hint hint) {
        for (Route route : routes) {
            if (!available(packages, route.intent)) continue;
            if (launcher.start(route.intent)) {
                if (hint != null && route.hint != null) hint.show(route.hint);
                return true;
            }
        }
        return false;
    }

    private static List<Route> overlayRoutes(Context context) {
        List<Route> routes = new ArrayList<>();
        String pkg = context.getPackageName();
        PackageManager packages = context.getPackageManager();

        // vivo / iQOO (OriginOS): the standard overlay intent opens an app
        // permission page without an overlay switch here, so use the vendor
        // overlay list first, which also accepts a search for this app.
        add(routes, new Intent("com.iqoo.secure.FLOATWINDOWMANAGER"), OVERLAY_LIST);
        add(routes, component("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.FloatWindowManagerActivity"), OVERLAY_LIST);
        add(routes, component("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.PurviewTabActivity"),
                "请在权限管理中选择「语流听写」→「所有权限」→ 开启「悬浮窗」");

        // MIUI (not HyperOS) shows the overlay switch directly on the app
        // permission page. HyperOS keeps it under "其他权限", where the standard
        // overlay list below is shorter and more reliable.
        if (miui() && !hyperOs() && miuiOptimization()) {
            add(routes, new Intent("miui.intent.action.APP_PERM_EDITOR")
                    .setComponent(new ComponentName("com.miui.securitycenter", "com.miui.permcenter.permissions.PermissionsEditorActivity"))
                    .putExtra("extra_pkgname", pkg), "请在权限页面中开启「悬浮窗」");
            add(routes, new Intent("miui.intent.action.APP_PERM_EDITOR")
                    .setComponent(new ComponentName("com.miui.securitycenter", "com.miui.permcenter.permissions.AppPermissionsEditorActivity"))
                    .putExtra("extra_pkgname", pkg), "请在权限页面中开启「悬浮窗」");
            add(routes, new Intent("miui.intent.action.APP_PERM_EDITOR").putExtra("extra_pkgname", pkg),
                    "请在权限页面中开启「悬浮窗」");
        }

        // Huawei EMUI publishes a dedicated overlay management page.
        add(routes, component("com.huawei.systemmanager", "com.huawei.systemmanager.addviewmonitor.AddViewMonitorActivity"), OVERLAY_LIST);

        // Meizu Flyme opens the permission settings of this app directly.
        add(routes, new Intent("com.meizu.safe.security.SHOW_APPSEC").putExtra("packageName", pkg),
                "请在权限管理中开启「悬浮窗」");
        add(routes, component("com.meizu.safe", "com.meizu.safe.security.AppSecActivity").putExtra("packageName", pkg),
                "请在权限管理中开启「悬浮窗」");

        // Android standard page. Android 11+ ignores the package filter on most
        // ROMs and opens the overlay list; both screens carry the switch.
        Uri uri = Uri.fromParts("package", pkg, null);
        add(routes, new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, uri), OVERLAY_STANDARD);
        add(routes, new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION), OVERLAY_STANDARD);

        // Huawei phone manager, then Samsung One UI app ops, then the legacy
        // ColorOS safecenter pages: pages for releases the standard route missed.
        add(routes, packages.getLaunchIntentForPackage("com.huawei.systemmanager"),
                "请在打开的系统中进入「权限管理」，找到「语流听写」并开启「悬浮窗」");
        if (samsung()) {
            Intent oneUi = new Intent();
            oneUi.setClassName("com.android.settings", "com.android.settings.Settings$AppOpsDetailsActivity");
            Bundle arguments = new Bundle();
            arguments.putString("package", pkg);
            oneUi.putExtra(":settings:show_fragment_args", arguments);
            oneUi.setData(uri);
            add(routes, oneUi, OVERLAY_APP);
        }
        add(routes, component("com.coloros.safecenter", "com.coloros.safecenter.sysfloatwindow.FloatWindowListActivity"), OVERLAY_LIST);
        add(routes, component("com.coloros.safecenter", "com.coloros.safecenter.permission.floatwindow.FloatWindowListActivity"), OVERLAY_LIST);
        add(routes, new Intent("action.coloros.safecenter.FloatWindowListActivity")
                .setComponent(new ComponentName("com.coloros.safecenter", "com.coloros.safecenter.permission.floatwindow.FloatWindowListActivity")), OVERLAY_LIST);
        add(routes, component("com.oplus.safecenter", "com.oplus.safecenter.sysfloatwindow.FloatWindowListActivity"), OVERLAY_LIST);
        add(routes, component("com.oplus.safecenter", "com.oplus.safecenter.permission.floatwindow.FloatWindowListActivity"), OVERLAY_LIST);
        add(routes, component("com.oppo.safe", "com.oppo.safe.permission.floatwindow.FloatWindowListActivity"), OVERLAY_LIST);
        add(routes, component("com.color.safecenter", "com.color.safecenter.permission.floatwindow.FloatWindowListActivity"), OVERLAY_LIST);

        // App details: OPPO's documented optimization jumps to the permission
        // list; other ROMs show the app info page.
        Intent details = appDetails(pkg);
        if (colorOs()) {
            Bundle extras = new Bundle();
            ArrayList<String> permissions = new ArrayList<>();
            permissions.add("android.permission.SYSTEM_ALERT_WINDOW");
            extras.putStringArrayList("permissionList", permissions);
            details.putExtras(extras);
            details.putExtra("isGetPermission", true);
        }
        add(routes, details, OVERLAY_APP_DETAILS);

        add(routes, new Intent(Settings.ACTION_MANAGE_APPLICATIONS_SETTINGS),
                "请在应用列表中选择「语流听写」→ 权限 → 开启「悬浮窗」");
        add(routes, new Intent(Settings.ACTION_SETTINGS), OVERLAY_MANUAL);
        return routes;
    }

    private static List<Route> accessibilityRoutes(Context context, ComponentName service) {
        List<Route> routes = new ArrayList<>();
        // vivo / iQOO (OriginOS): the public details intent is guarded by a vivo
        // signature permission, and the accessibility list page clears third-party
        // services when it resumes. Open the service details directly through the
        // exported settings host so Back returns to this app and the list never runs.
        add(routes, vivoAccessibilityDetail(context, service), ACCESSIBILITY_DETAIL);
        // API 26+ service details. Several ROMs protect this activity with a
        // signature permission, so a failed start falls through to the list.
        add(routes, new Intent("android.settings.ACCESSIBILITY_DETAILS_SETTINGS")
                .putExtra(Intent.EXTRA_COMPONENT_NAME, service.flattenToString()), null);
        add(routes, new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), ACCESSIBILITY_LIST);
        add(routes, appDetails(context.getPackageName()),
                "请在应用信息中进入「无障碍」，开启「语流 · 直接输入」");
        add(routes, new Intent(Settings.ACTION_SETTINGS), ACCESSIBILITY_MANUAL);
        return routes;
    }

    private static Intent component(String pkg, String cls) {
        return new Intent().setComponent(new ComponentName(pkg, cls));
    }

    private static Intent component(ComponentName name) {
        return new Intent().setComponent(name);
    }

    private static boolean available(Context context, Intent intent) {
        if (intent.getComponent() != null) return available(context.getPackageManager(), intent);
        String pkg = intent.getPackage();
        if (pkg != null && !installed(context, pkg)) return false;
        try { return intent.resolveActivity(context.getPackageManager()) != null; }
        catch (SecurityException denied) { return false; }
    }

    private static boolean available(PackageManager packages, Intent intent) {
        ComponentName component = intent.getComponent();
        if (component != null) {
            try { packages.getActivityInfo(component, 0); return true; }
            catch (PackageManager.NameNotFoundException | SecurityException missing) { return false; }
        }
        try { return intent.resolveActivity(packages) != null; }
        catch (SecurityException denied) { return false; }
    }

    /** ColorOS ships several generations of autostart pages; look for the page in the vendor packages. */
    private static List<ComponentName> colorOsAutostartActivities(Context context) {
        String[] packages = {
                "com.oplus.safecenter", "com.coloros.safecenter", "com.oplus.battery",
                "com.coloros.safe", "com.oppo.safe", "com.oneplus.security",
                "com.coloros.phonemanager", "com.oplus.phonemanager"
        };
        List<ComponentName> found = new ArrayList<>();
        PackageManager manager = context.getPackageManager();
        for (String pkg : packages) {
            try {
                PackageInfo info = manager.getPackageInfo(pkg, PackageManager.GET_ACTIVITIES);
                if (info.activities == null) continue;
                for (ActivityInfo activity : info.activities) {
                    String name = activity.name;
                    if (name == null) continue;
                    String lower = name.toLowerCase(Locale.ROOT);
                    if (!lower.contains("startupapplist") && !lower.contains("autostart")) continue;
                    ComponentName component = new ComponentName(activity.packageName, activity.name);
                    if (!found.contains(component)) found.add(component);
                }
            } catch (PackageManager.NameNotFoundException | SecurityException missing) { }
        }
        return found;
    }

    private static boolean knownAutostartVendor() {
        String maker = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        return colorOs() || maker.contains("xiaomi") || maker.contains("redmi") || maker.contains("poco")
                || maker.contains("huawei") || maker.contains("honor") || maker.contains("hihonor")
                || maker.contains("meizu");
    }

    private static Intent vivoAccessibilityDetail(Context context, ComponentName service) {
        PackageManager packages = context.getPackageManager();
        ResolveInfo info = packages.resolveService(
                new Intent("android.accessibilityservice.AccessibilityService").setComponent(service),
                PackageManager.GET_META_DATA);
        Bundle arguments = new Bundle();
        arguments.putString("preference_key", service.flattenToString());
        String title = "语流 · 直接输入";
        if (info != null) {
            arguments.putParcelable("resolve_info", info);
            CharSequence label = info.loadLabel(packages);
            if (label != null) title = label.toString();
        }
        arguments.putString("title", title);
        arguments.putCharSequence("summary", "");
        arguments.putCharSequence("intro", "");
        arguments.putParcelable("component_name", service);
        arguments.putInt("animated_image_res", 0);
        arguments.putInt("metrics_category", 0);
        arguments.putBoolean("checked", accessibilityOn(context, service));
        int description = context.getResources().getIdentifier(
                "direct_input_purpose", "string", context.getPackageName());
        if (description != 0) arguments.putString("html_description", context.getString(description));
        Intent intent = new Intent(Intent.ACTION_MAIN)
                .setComponent(new ComponentName("com.android.settings", "com.vivo.settings.VivoSubSettings"))
                .addCategory(Intent.CATEGORY_DEFAULT)
                // Keep the system page out of our task: resuming a vivo accessibility
                // settings page clears this service, and the launcher icon must return to
                // the app, not to the settings page left on top of our task.
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_MULTIPLE_TASK
                        | Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS);
        intent.putExtra(":settings:show_fragment",
                "com.android.settings.accessibility.ToggleAccessibilityServicePreferenceFragment");
        intent.putExtra(":settings:show_fragment_args", arguments);
        intent.putExtra(":settings:show_fragment_as_subsetting", true);
        return intent;
    }

    private static boolean accessibilityOn(Context context, ComponentName service) {
        String enabled = Settings.Secure.getString(context.getContentResolver(),
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        if (enabled == null) return false;
        String list = ":" + enabled + ":";
        return list.contains(":" + service.flattenToString() + ":")
                || list.contains(":" + service.flattenToShortString() + ":");
    }

    private static boolean installed(Context context, String pkg) {
        try {
            context.getPackageManager().getPackageInfo(pkg, 0);
            return true;
        } catch (PackageManager.NameNotFoundException missing) {
            return false;
        }
    }

    private static Intent appDetails(String pkg) {
        return new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", pkg, null));
    }

    private static boolean colorOs() {
        String maker = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        return maker.contains("oppo") || maker.contains("oneplus") || maker.contains("realme");
    }

    private static boolean samsung() {
        String maker = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        return maker.contains("samsung");
    }

    private static boolean miui() {
        return propertyExists("ro.miui.ui.version.name", "ro.miui.ui.version.code");
    }

    private static boolean hyperOs() {
        return propertyExists("ro.mi.os.version.name", "ro.mi.os.version.code", "ro.mi.os.version.incremental");
    }

    /**
     * MIUI and HyperOS can disable system optimization in developer options,
     * which also disables the vendor permission editor. The property values
     * match XXPermissions' DeviceOs detection.
     */
    private static boolean miuiOptimization() {
        try {
            Class<?> properties = Class.forName("android.os.SystemProperties");
            String cts = String.valueOf(properties.getMethod("get", String.class, String.class)
                    .invoke(null, "ro.miui.cts", ""));
            return (Boolean) properties.getMethod("getBoolean", String.class, boolean.class)
                    .invoke(null, "persist.sys.miui_optimization", !"1".equals(cts));
        } catch (Exception ignored) {
            return true;
        }
    }

    private static String property(String key) {
        try {
            Class<?> properties = Class.forName("android.os.SystemProperties");
            Object value = properties.getMethod("get", String.class, String.class).invoke(null, key, "");
            return value == null ? "" : value.toString();
        } catch (Exception ignored) {
            return "";
        }
    }

    private static boolean propertyExists(String... keys) {
        for (String key : keys) {
            if (!property(key).isEmpty()) return true;
        }
        return false;
    }

    private static void add(List<Route> routes, Intent intent, String hint) {
        if (intent != null) routes.add(new Route(intent, hint));
    }

    private static final class Route {
        final Intent intent;
        final String hint;

        Route(Intent intent, String hint) {
            this.intent = intent;
            this.hint = hint;
        }
    }
}
