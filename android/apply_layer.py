"""Adapt the pinned Android layer to the WordCraft workspace's own winit revision."""
from pathlib import Path
import sys
import runpy

layer = Path(sys.argv[1]).resolve()
driver = layer / "apply_layer.py"
vendor = layer / "overlay/vendor/winit/src/platform_impl/android"
patch = layer / "winit-patch"
patch.mkdir(exist_ok=True)
(patch / "input_state.rs").write_bytes((vendor / "input_state.rs").read_bytes())

# Use CraftWord mouse and modifier helpers against the pinned upstream winit.
adapter = (vendor / "mod.rs").read_text()
start = adapter.index("                let mods = input_state::modifiers(motion_event.meta_state().0, None);")
end = adapter.index("                let phase = match motion_event.action()", start)
mouse = adapter[start:end]
if not all(x in mouse for x in ("ToolType::Mouse", "MouseInput", "MouseWheel", "return input_status")):
    raise RuntimeError("Review the Android mouse adapter")

def insert_once(text, anchor, addition):
    if text.count(anchor) != 1:
        raise RuntimeError(f"Review the winit patch anchor: {anchor}")
    return text.replace(anchor, addition + anchor)

def adapt_mouse(mod):
    text = mod.read_text()
    text = insert_once(text, "use android_activity::input::{InputEvent,",
                       "mod input_state;\nuse android_activity::input::{Axis, Source, ToolType};\n")
    text = insert_once(text, "    pending_redraw: bool,",
                       "    mouse_buttons: u32,\n    mouse_inside: bool,\n")
    text = insert_once(text, "            pending_redraw: false,",
                       "            mouse_buttons: 0,\n            mouse_inside: false,\n")
    text = insert_once(text, "                let phase = match motion_event.action()", mouse)
    text = insert_once(text, "                    HAS_FOCUS.store(false, Ordering::Relaxed);", """
                    for (button, state) in input_state::mouse_buttons(self.mouse_buttons, 0) {
                        callback(event::Event::WindowEvent {
                            window_id: window::WindowId(WindowId),
                            event: event::WindowEvent::MouseInput {
                                device_id: event::DeviceId(DeviceId(0)), state, button,
                            },
                        }, self.window_target());
                    }
                    self.mouse_buttons = 0;
                    self.mouse_inside = false;
""")
    # Emit modifier changes before each key so egui sees the chord, including Ctrl+A.
    text = insert_once(text, "    pending_redraw: bool,", "    modifiers: crate::keyboard::ModifiersState,\n")
    text = insert_once(text, "            pending_redraw: false,",
                       "            modifiers: crate::keyboard::ModifiersState::empty(),\n")
    text = insert_once(text, "                        let key_char = keycodes::character_map_and_combine_key(", """
                        let mods = input_state::modifiers(key.meta_state().0,
                            Some((keycode.into(), state == event::ElementState::Pressed)));
                        if mods != self.modifiers {
                            self.modifiers = mods;
                            callback(event::Event::WindowEvent {
                                window_id: window::WindowId(WindowId),
                                event: event::WindowEvent::ModifiersChanged(mods.into()),
                            }, self.window_target());
                        }
""")
    text = insert_once(text, "                    HAS_FOCUS.store(false, Ordering::Relaxed);", """
                    self.modifiers = crate::keyboard::ModifiersState::empty();
                    callback(event::Event::WindowEvent {
                        window_id: window::WindowId(WindowId),
                        event: event::WindowEvent::ModifiersChanged(self.modifiers.into()),
                    }, self.window_target());
""")
    # WordCraft's Java input connection owns soft keyboard visibility. Keep focus
    # and IME composition notifications, but don't show the system IME a second time.
    native_ime = """    pub fn set_ime_allowed(&self, allowed: bool) {
        if allowed {
            self.app.show_soft_input(true);
        } else {
            self.app.hide_soft_input(true);
        }
    }"""
    if text.count(native_ime) != 1:
        raise RuntimeError("Review Android native IME hook")
    text = text.replace(native_ime, "    pub fn set_ime_allowed(&self, _allowed: bool) {}")
    # Android also sends ConfigChanged for keyboard attachment and removal.
    text = insert_once(text, "    pending_redraw: bool,", "    last_scale: f64,\n")
    text = insert_once(text, "            pending_redraw: false,",
                       "            last_scale: MonitorHandle::new(android_app.clone()).scale_factor(),\n")
    old = """                    let old_scale_factor = monitor.scale_factor();
                    let scale_factor = monitor.scale_factor();
                    if (scale_factor - old_scale_factor).abs() < f64::EPSILON {"""
    if text.count(old) != 1:
        raise RuntimeError("Review winit Android configuration changes")
    text = text.replace(old, """                    let scale_factor = monitor.scale_factor();
                    let old_scale_factor = std::mem::replace(&mut self.last_scale, scale_factor);
                    self.pending_redraw = true;
                    if (scale_factor - old_scale_factor).abs() > f64::EPSILON {""")
    # NativeActivity's input queue receives window pixels. Android reports the
    # actual position of its content view, a sibling matching our SurfaceView.
    text = insert_once(text, "    pending_redraw: bool,", "    system_gesture: bool,\n")
    text = insert_once(text, "            pending_redraw: false,", "            system_gesture: false,\n")
    text = insert_once(text, "                let mods = input_state::modifiers(motion_event.meta_state().0, None);", """
                let bounds = android_app.content_rect();
                let (left, top) = (bounds.left as f32, bounds.top as f32);
                let outside = bounds.right > bounds.left && bounds.bottom > bounds.top &&
                    motion_event.pointers().next().is_some_and(|p| {
                        p.x() < left || p.y() < top ||
                        p.x() >= bounds.right as f32 || p.y() >= bounds.bottom as f32
                    });
                let action = motion_event.action();
                if action == MotionAction::Down {
                    self.system_gesture = outside;
                }
                if self.system_gesture {
                    if matches!(action, MotionAction::Up | MotionAction::Cancel) {
                        self.system_gesture = false;
                    }
                    return InputStatus::Unhandled;
                }
                if outside && matches!(action, MotionAction::HoverMove | MotionAction::HoverEnter | MotionAction::Scroll) {
                    return InputStatus::Unhandled;
                }
""")
    for old, new in [
        ("x: pointer.x() as _, y: pointer.y() as _", "x: (pointer.x() - left) as _, y: (pointer.y() - top) as _"),
        ("(p.x() as f64, p.y() as f64)", "((p.x() - left) as f64, (p.y() - top) as f64)"),
    ]:
        if text.count(old) != 1:
            raise RuntimeError(f"Review physical pointer coordinates: {old}")
        text = text.replace(old, new)
    mod.write_text(text)

# Inject before the driver's existing vendoring and workspace registration.
source = driver.read_text()
start = source.index("        # The patch is written against the file formatted")
end = source.index('        shutil.copy(patch / "input_state.rs"', start)
source = source[:start] + "        adapt_mouse(mod)\n" + source[end:]
driver.write_text(source)
runpy.run_path(str(driver), init_globals={"adapt_mouse": adapt_mouse}, run_name="__main__")
if 'winit = { path = "vendor/winit-android" }' not in Path("Cargo.toml").read_text():
    raise RuntimeError("Android mouse support was skipped")

# Keep UI catalog and engine on the same app-private font directory.
def edit_android(path, anchor, replacement):
    target = Path(path)
    content = target.read_text(encoding="utf-8")
    if content.count(anchor) != 1:
        raise RuntimeError(f"Android hook changed: {path}: {anchor}")
    target.write_text(content.replace(anchor, replacement), encoding="utf-8")

ui_src = "crates/ui-egui/src/"
edit_android(ui_src + "app.rs", "font_generation: wordcraft_fonts::FontDb::global().generation(),",
             "font_generation: if cfg!(target_os = \"android\") { u64::MAX } else { wordcraft_fonts::FontDb::global().generation() },")
edit_android(ui_src + "app/fonts.rs", "        self.font_generation = generation;", """        self.font_generation = generation;
        #[cfg(target_os = "android")]
        if let Some(dir) = db.user_font_dir() {
            let catalog = self.font_catalog();
            catalog.set_app_dirs(vec![dir]);
            catalog.rescan();
        }""")

title = ui_src + "chrome/title_bar.rs"
anchor = "    let initials: String = app.session.user_initials()"
edit_android(title, anchor, '    #[cfg(target_os = "android")]\n    ui.add_space(12.0);\n' + anchor)
android = Path("packaging/android")
provider = android / "java/ai/storyteller/wordcraft/CraftFonts.java"
provider.write_bytes(Path(__file__).with_name("CraftFonts.java").read_bytes())
manifest = android / "AndroidManifest.xml"
edit_android(manifest, "<application ", """<permission android:name="ai.storyteller.wordcraft.android.permission.READ_FONTS"
        android:protectionLevel="signature" />
    <application """)
edit_android(manifest, "</application>", """    <provider android:name="ai.storyteller.wordcraft.CraftFonts"
            android:authorities="ai.storyteller.wordcraft.android.fonts"
            android:permission="ai.storyteller.wordcraft.android.permission.READ_FONTS"
            android:exported="true" android:grantUriPermissions="false" />
    </application>""")

activity = "ai.storyteller.wordcraft.WordCraftActivity"
java = provider.with_name("WordCraftActivity.java")
# Huawei freeform windows need the system caption while the editor has focus.
anchor = f'<activity android:name="{activity}"'
edit_android(manifest, anchor, anchor + ' android:resizeableActivity="true"')
# Android owns the window decorations. The native renderer gets only the child surface.
anchor = "ime = new ImeLayout(this);"
edit_android(java, anchor, anchor + """
                android.view.SurfaceView document = new android.view.SurfaceView(this);
                document.setFocusable(false);
                document.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                document.getHolder().setFormat(android.graphics.PixelFormat.OPAQUE);
                document.getHolder().addCallback(this);
                ime.addView(document, new FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));""")
anchor = '                Log.i(TAG, "input layout installed; focused=" + ime.hasFocus());'
edit_android(java, anchor, """                getWindow().takeSurface(null);
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
                if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
                else {
                    View decor = getWindow().getDecorView();
                    decor.setSystemUiVisibility(decor.getSystemUiVisibility()
                            | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
                }
                getWindow().getDecorView().getViewTreeObserver().addOnGlobalLayoutListener(
                        () -> fitSystemBars(content));
                statusDecor = getWindow().getDecorView();
                statusDecor.getOverlay().add(railStrip);
                applyBarTheme("dark".equals(systemTheme()));
                content.requestApplyInsets();
""" + anchor)
# Keep Android's focus/IME logic. Remove only the old forced immersive flags.
activity_text = java.read_text(encoding="utf-8")
start = activity_text.index("        if (focused) {\n            getWindow().getDecorView().setSystemUiVisibility(")
last_flag = "View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);"
end = activity_text.index("\n        }", activity_text.index(last_flag, start)) + len("\n        }")
java.write_text(activity_text[:start] + activity_text[end:],encoding="utf-8")
anchor = "    @Override public void onWindowFocusChanged(boolean focused) {"
edit_android(java, anchor, """    private final int[] contentOrigin = new int[2];
    private final int[] documentOrigin = new int[2];
    private int lastInsetLog = -1;

    // Layout owns the inset. File animations only invalidate the strip, never the surface.
    private volatile View statusDecor;
    private final java.util.concurrent.atomic.AtomicBoolean railQueued = new java.util.concurrent.atomic.AtomicBoolean();
    private static final class RailPixels {
        final int left, right, color;
        RailPixels(int l, int r, int c) { left = l; right = r; color = c; }
    }
    private volatile RailPixels railPixels = new RailPixels(0, 0, 0);
    private final android.graphics.drawable.Drawable railStrip = new android.graphics.drawable.Drawable() {
        private final android.graphics.Paint paint = new android.graphics.Paint();
        @Override public void draw(android.graphics.Canvas canvas) {
            android.graphics.Rect bounds = getBounds();
            RailPixels rail = railPixels;
            int l = Math.max(bounds.left, bounds.left + rail.left);
            int r = Math.min(bounds.right, bounds.left + rail.right);
            if (r <= l || bounds.isEmpty()) return;
            paint.setColor(rail.color);
            canvas.drawRect(l, bounds.top, r, bounds.bottom, paint);
        }
        @Override public void setAlpha(int alpha) {}
        @Override public void setColorFilter(android.graphics.ColorFilter filter) {}
        @Override public int getOpacity() { return android.graphics.PixelFormat.TRANSLUCENT; }
    };

    public void setBarTheme(boolean dark) {
        runOnUiThread(() -> applyBarTheme(dark));
    }

    // Keep only the newest frame if Android coalesces multiple animation updates.
    public void setRailPixels(int left, int right, int color) {
        railPixels = new RailPixels(left, right, color);
        View decor = statusDecor;
        if (decor != null && railQueued.compareAndSet(false, true)) {
            decor.postOnAnimation(() -> {
                railQueued.set(false);
                railStrip.invalidateSelf();
            });
        }
    }

    @SuppressWarnings("deprecation")
    private void applyBarTheme(boolean dark) {
        int color = dark ? 0xff202020 : 0xfff5f5f5;
        android.view.Window window = getWindow();
        window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        window.clearFlags(WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS);
        window.setStatusBarColor(android.graphics.Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 29) window.setStatusBarContrastEnforced(false);
        // Edge-to-edge devices draw transparent bars over the inset padding.
        if (ime != null) ime.setBackgroundColor(color);
        window.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(color));
        if (Build.VERSION.SDK_INT >= 30) {
            android.view.WindowInsetsController c = window.getInsetsController();
            int mask = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS;
            if (c != null) c.setSystemBarsAppearance(dark ? 0 : mask, mask);
        } else {
            View v = window.getDecorView();
            int mask = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            int flags = v.getSystemUiVisibility();
            v.setSystemUiVisibility(dark ? flags & ~mask : flags | mask);
        }
    }

    private void fitSystemBars(ViewGroup content) {
        if (ime == null || content.getWidth() == 0) return;
        android.view.WindowInsets insets = content.getRootWindowInsets();
        if (insets == null) return;
        int top, left, right, bottom;
        if (Build.VERSION.SDK_INT >= 30) {
            android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                    | android.view.WindowInsets.Type.displayCutout());
            top = bars.top; left = bars.left; right = bars.right; bottom = bars.bottom;
        } else {
            top = insets.getSystemWindowInsetTop();
            left = insets.getSystemWindowInsetLeft();
            right = insets.getSystemWindowInsetRight();
            bottom = insets.getSystemWindowInsetBottom();
        }
        // Subtract space the window manager has already reserved. The content
        // parent is outside the padded IME wrapper, so padding cannot feed back.
        content.getLocationInWindow(contentOrigin);
        View decor = getWindow().getDecorView();
        int x = Math.max(0, left - contentOrigin[0]);
        // Let both native views share a single origin. Keep the system caption outside.
        int inset = Math.max(0, top - contentOrigin[1]);
        int status = Build.VERSION.SDK_INT >= 30
                ? insets.getInsets(android.view.WindowInsets.Type.statusBars()).top : top;
        int caption = Build.VERSION.SDK_INT >= 30
                ? insets.getInsets(android.view.WindowInsets.Type.captionBar()).top : 0;
        // Use the same physical origin for File, transition and editor.
        int y = inset;
        int stripHeight = isInMultiWindowMode() || caption > 0 ? 0 : Math.min(status, top);
        int r = Math.max(0, right - (decor.getWidth() - contentOrigin[0] - content.getWidth()));
        int b = Math.max(0, bottom - (decor.getHeight() - contentOrigin[1] - content.getHeight()));
        if (ime.getPaddingLeft()!=x || ime.getPaddingTop()!=y || ime.getPaddingRight()!=r || ime.getPaddingBottom()!=b) {
            ime.setPadding(x,y,r,b);
            return;
        }
        nativeView.getLocationInWindow(documentOrigin);
        int origin = documentOrigin[0];
        int end = origin + nativeView.getWidth();
        android.graphics.Rect old = railStrip.getBounds();
        if (old.left != origin || old.right != end || old.bottom != stripHeight) {
            railStrip.setBounds(origin, 0, end, stripHeight);
            railStrip.invalidateSelf();
        }
        int stamp = java.util.Arrays.hashCode(new int[]{documentOrigin[0],documentOrigin[1],nativeView.getWidth(),nativeView.getHeight(),top});
        if (stamp != lastInsetLog) {
            lastInsetLog = stamp;
            Log.i(TAG, "Android surface: multi=" + isInMultiWindowMode() + " barsTop=" + top
                    + " x=" + documentOrigin[0] + " y=" + documentOrigin[1]
                    + " size=" + nativeView.getWidth() + "x" + nativeView.getHeight());
        }
    }

""" + anchor)

# Use a separate queue: opening a font must never replace the active document.
font_types = ["font/ttf", "font/otf", "application/x-font-ttf", "application/x-font-otf",
              "application/x-font-truetype", "application/x-font-opentype", "application/vnd.ms-opentype"]
data = "\n".join(f'                <data android:mimeType="{kind}" />' for kind in font_types)
edit_android(manifest, "</activity>", """    <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <data android:scheme="content" />
""" + data + """
            </intent-filter>
            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <data android:scheme="content" android:host="*" android:mimeType="application/octet-stream" />
                <data android:pathPattern=".*\\\\.ttf" />
                <data android:pathPattern=".*\\\\.otf" />
            </intent-filter>
        </activity>""")

anchor = "    private void handleIntent(Intent intent) {"
edit_android(java, anchor, """    private final java.util.Queue<String> fontsToInstall = new java.util.concurrent.ConcurrentLinkedQueue<>();

    public String pollFontImport() {
        String path = fontsToInstall.poll();
        return path == null ? "" : path;
    }

    public void fontNotice(String message) {
        runOnUiThread(() -> android.widget.Toast.makeText(this, message, android.widget.Toast.LENGTH_LONG).show());
    }

    private void stageFont(Uri uri, String ext) {
        new Thread(() -> {
            File tmp = null;
            try {
                tmp = File.createTempFile("import-", ext, getCacheDir());
                try (InputStream in = getContentResolver().openInputStream(uri);
                     FileOutputStream out = new FileOutputStream(tmp)) {
                    if (in == null) throw new java.io.IOException();
                    byte[] buf = new byte[65536];
                    int count, total = 0;
                    while ((count = in.read(buf)) > 0) {
                        total += count;
                        if (total > (50 << 20)) throw new java.io.IOException();
                        out.write(buf, 0, count);
                    }
                }
                fontsToInstall.add(tmp.getAbsolutePath());
            } catch (Exception failure) {
                if (tmp != null) tmp.delete();
                fontNotice("无法读取字体，请检查文件权限和大小（上限 50 MB）");
            }
        }, "WordCraft-font").start();
    }

""" + anchor)
anchor = "        intent.setData(null);"
edit_android(java, anchor, """        String mime = intent.getType();
        intent.setData(null);
        if ("content".equals(uri.getScheme())) {
            String name;
            try { name = displayName(uri, ""); } catch (RuntimeException ignored) { name = ""; }
            if (name.isEmpty() && uri.getLastPathSegment() != null) name = uri.getLastPathSegment();
            String lower = name.toLowerCase(java.util.Locale.ROOT);
            if (lower.endsWith(".ttf") || lower.endsWith(".otf")
                    || java.util.Arrays.asList(""" + ", ".join(f'"{kind}"' for kind in font_types) + """).contains(mime)) {
                String ext = lower.endsWith(".otf") || (mime != null && (mime.contains("otf") || mime.contains("opentype"))) ? ".otf" : ".ttf";
                new android.app.AlertDialog.Builder(this).setTitle("导入字体到 WordCraft？")
                    .setMessage(name).setNegativeButton("取消", null)
                    .setPositiveButton("导入", (dialog, which) -> stageFont(uri, ext)).show();
                return;
            }
        }""")

anchor = "        self.word.logic(ctx);"
edit_android("apps/wordcraft-android/src/lib.rs", anchor, """
        if let Some(path) = read_string(&self.android, "pollFontImport").filter(|p| !p.is_empty()) {
            let result = self.word.run("font.add", serde_json::json!({"path": &path}));
            let _ = std::fs::remove_file(&path);
            let message = match result {
                Ok(value) => {
                    let family = value["families"][0].as_str().unwrap_or("");
                    if value.get("warning").is_some() { format!("仅本次可用：{family}") }
                    else { format!("已导入字体：{family}") }
                }
                Err(error) => format!("字体未导入：{error}"),
            };
            let _ = with_activity(&self.android, |env, activity| {
                let text = env.new_string(message)?;
                env.call_method(activity, "fontNotice", "(Ljava/lang/String;)V", &[JValue::from(&text)])?;
                Ok(())
            });
            ctx.request_repaint();
        }
""" + anchor)

# The normal save is throttled. Persist a font toggle before the activity can be dismissed.
anchor = "        self.word.ui(ui);"
edit_android("apps/wordcraft-android/src/lib.rs", anchor, """        let fonts_before = wordcraft_fonts::FontDb::global().generation();
        self.word.ui(ui);
        if wordcraft_fonts::FontDb::global().generation() != fonts_before {
            self.last_check = Instant::now().checked_sub(Duration::from_secs(5)).unwrap_or_else(Instant::now);
            self.save_prefs();
        }""")

# Finger swipes over the Android canvas arrive as point-based wheel events.
# Keep notch scrolling and previously saved choices independent.
scroll = ui_src + "scroll.rs"
edit_android(scroll, "pub enum ScrollSpeed {", """pub enum ScrollSpeed {
    /// One quarter of the normal point-based speed.
    SuperSlow,""")
anchor = "    pub const ALL: [Self; 3] = [Self::Slow, Self::Normal, Self::Fast];"
edit_android(scroll, anchor, anchor + """
    pub const TOUCH: [Self; 4] = [Self::SuperSlow, Self::Slow, Self::Normal, Self::Fast];

    pub const fn touch_default() -> Self { Self::SuperSlow }""")
edit_android(scroll, '            Self::Slow => "slow",', '''            Self::SuperSlow => "super_slow",
            Self::Slow => "slow",''')
edit_android(scroll, '            "slow" => Some(Self::Slow),', '''            "super_slow" | "super slow" => Some(Self::SuperSlow),
            "slow" => Some(Self::Slow),''')
edit_android(scroll, '            Self::Slow => "Slow",', '''            Self::SuperSlow => "Super Slow",
            Self::Slow => "Slow",''')
edit_android(scroll, "            Self::Slow => 0.5,", """            Self::SuperSlow => 0.25,
            Self::Slow => 0.5,""")
edit_android(ui_src + "prefs.rs", 'default, alias = "touchpadScrollSpeed"',
             'default = "ScrollSpeed::touch_default", alias = "touchpadScrollSpeed"')
edit_android(ui_src + "prefs.rs", "touchpad_scroll_speed: ScrollSpeed::default(),",
             "touchpad_scroll_speed: ScrollSpeed::touch_default(),")
edit_android(ui_src + "options.rs",
             "app.ui.touchpad_scroll_speed.code(), entries(ScrollSpeed::ALL.iter().map(|s| (s.code(), tl!(s.label()))))",
             """app.ui.touchpad_scroll_speed.code(), entries(ScrollSpeed::TOUCH.iter().map(|s| {
                    let label = match s {
                        ScrollSpeed::SuperSlow => match crate::i18n::current().code() {
                            "zh-hans" | "zh-hant" => "超慢 (1×)",
                            _ => "Super Slow (1×)",
                        },
                        _ => tl!(s.label()),
                    };
                    (s.code(), label)
                }))""")
edit_android(ui_src + "app/commands.rs", "Some(s) => self.ui.scroll_speed = s,",
             "Some(crate::scroll::ScrollSpeed::SuperSlow) => return Some(Err(format!(\"unknown scroll speed {v:?}; use slow, normal or fast\"))),\n                        Some(s) => self.ui.scroll_speed = s,")
edit_android(ui_src + "app/commands.rs", "unknown touchpad scroll speed {v:?}; use slow, normal or fast",
             "unknown touchpad scroll speed {v:?}; use super_slow, slow, normal or fast")
edit_android(ui_src + "app/commands.rs", "`slow`, `normal` (the default) or `fast`: touchpad scroll speed on Wayland",
             "`super_slow` (the default), `slow`, `normal` or `fast`: Android touch scrolling")

# File sidebar motion follows the global animation policy when enabled.
for file, anchor, extra in [
    ("prefs.rs", "    pub caret_animation: bool,", "    pub sidebar_animation: bool,"),
    ("prefs.rs", "            caret_animation: true,", "            sidebar_animation: true,"),
    ("window_ui.rs", "            caret_animation: _,", "            sidebar_animation: _,"),
    ("options.rs", '                ("advanced.caretAnimation", Bool(ui.caret_animation)),',
     '                ("advanced.sidebarAnimation", Bool(ui.sidebar_animation)),'),
    ("options.rs", '            ("advanced.caretAnimation", Bool(v)) => self.run("ui.caretAnimation", json!({"value": v})),',
     '            ("advanced.sidebarAnimation", Bool(v)) => self.run("ui.sidebarAnimation", json!({"value": v})),'),
    ("app/commands.rs", '            | "ui.caretAnimation"', '            | "ui.sidebarAnimation"'),
]:
    edit_android(ui_src + file, anchor, anchor + "\n" + extra)
anchor = 'vec![b("advanced.caretAnimation",'
edit_android(ui_src + "options.rs", anchor, """vec![b("advanced.sidebarAnimation", match crate::i18n::current().code() {
                    "zh-hans" => "文件侧边栏动画",
                    "zh-hant" => "檔案側邊欄動畫",
                    _ => "Animate the File sidebar",
                }, app.ui.sidebar_animation), b("advanced.caretAnimation",""")
anchor = '            "ui.caretAnimation" => {'
edit_android(ui_src + "app/commands.rs", anchor, """            "ui.sidebarAnimation" => {
                match p.get("value") {
                    None => {}
                    Some(Value::Bool(on)) => self.ui.sidebar_animation = *on,
                    Some(_) => return Some(Err("expected a boolean".into())),
                }
                json!({"sidebarAnimation": self.ui.sidebar_animation})
            }
""" + anchor)

# Scan with the same face checks as install_font, without registering fonts in the live document.
user = "crates/fonts/src/fontdb/user.rs"
code = Path(user).read_text(encoding="utf-8")
start = code.index("        if FileRef::new(&sfnt).is_err()", code.index("    fn add_user_faces("))
end = code.index("        let families = |faces:", start)
validation = code[start:end]
edit_android(user, validation, "        let (file, _, new) = Self::validated_faces(name, sfnt)?;\n")
anchor = "    /// Check the faces in " + chr(96) + "sfnt" + chr(96) + " and add the new ones, recording them as a user font."
edit_android(user, anchor, """    fn validated_faces(name: &str, sfnt: Vec<u8>)
        -> Result<(String, Arc<Vec<u8>>, Vec<Arc<super::FontFace>>), UserFontError> {
""" + validation + """        Ok((file, data, new))
    }

    pub fn inspect_android_font(&self, name: &str, sfnt: Vec<u8>)
        -> Result<(String, Vec<(String, String)>, Arc<Vec<u8>>), UserFontError> {
        let (file, data, new) = Self::validated_faces(name, sfnt)?;
        let current = self.read_faces();
        let faces = new.iter().filter(|f| !current.iter().any(|g|
            g.family.eq_ignore_ascii_case(&f.family) && g.style.eq_ignore_ascii_case(&f.style)))
            .map(|f| (f.family.clone(), f.style.clone())).collect();
        Ok((file, faces, data))
    }

""" + anchor)

host = "apps/wordcraft-android/src/lib.rs"
Path(host).with_name("font_batch.rs").write_bytes(Path(__file__).with_name("font_batch.rs").read_bytes())
edit_android("apps/wordcraft-android/Cargo.toml", "[dependencies]", "[dependencies]\nzip = { workspace = true }")
edit_android(host, "use android_activity::AndroidApp;", "mod font_batch;\nuse android_activity::AndroidApp;")
anchor = '        let fonts_dir = dir.join("fonts");'
edit_android(host, anchor, anchor + "\n        font_batch::activate(&fonts_dir);")
anchor = "        self.word.logic(ctx);"
edit_android(host, anchor, """        let pick = egui::Id::new("android.pick_font_bundle");
        if ctx.data_mut(|d| d.remove_temp::<bool>(pick)).unwrap_or(false) {
            let _ = with_activity(&self.android, |env, activity| {
                env.call_method(activity, "pickFontBundle", "()V", &[])?;
                Ok(())
            });
        }
        if let Some(path) = read_string(&self.android, "pollFontBundle").filter(|p| !p.is_empty()) {
            font_batch::start(self.android.clone(), path);
        }
        if let Some(status) = read_string(&self.android, "fontStatus") {
            if status.starts_with('P') { ctx.request_repaint_after(Duration::from_millis(100)); }
            ctx.data_mut(|d| d.insert_temp(egui::Id::new("android.font_status"), status));
        }
""" + anchor)
anchor = "        super.onActivityResult(request, result, data);"
edit_android(java, anchor, anchor + """
        if (request == FONT_PICK) {
            if (result == RESULT_OK && data != null && data.getData() != null) readFontBundle(data.getData());
            return;
        }""")
anchor = "    public String pollFontImport() {"
edit_android(java, anchor, Path(__file__).with_name("font_batch.java.inc").read_text(encoding="utf-8") + anchor)

# Once the IME has opened, respect the user's explicit dismissal.
content = java.read_text(encoding="utf-8")
start = content.rindex("    /**", 0, content.index("    private void keepKeyboardUp()"))
end = content.index("    private void tryShowKeyboard(", start)
edit_android(java, content[start:end], "    private int keyboardRequest;\n\n")
edit_android(java, "private void tryShowKeyboard(final int attemptsLeft) {",
             "private void tryShowKeyboard(final int request, final int attemptsLeft) {")
edit_android(java, "        if (!wantKeyboard || ime == null) return;",
             "        if (request != keyboardRequest || !wantKeyboard || ime == null || (Build.VERSION.SDK_INT >= 30 && keyboardVisible())) return;")
edit_android(java, "if (!shown && attemptsLeft > 0)", "if (!shown && attemptsLeft > 0 && !keyboardVisible())")
edit_android(java, "tryShowKeyboard(attemptsLeft - 1);", "tryShowKeyboard(request, attemptsLeft - 1);")
edit_android(java, "                wantKeyboard = show;", """                final int request = ++keyboardRequest;
                wantKeyboard = show;""")
edit_android(java, """                    ime.post(new Runnable() { @Override public void run() { tryShowKeyboard(8); } });
                    keepKeyboardUp();""", """                    ime.post(new Runnable() { @Override public void run() { tryShowKeyboard(request, 2); } });""")

# A stationary long press requests the context menu. A selection drag only releases Primary.
edit_android(host, "    mode: Mode,", """    mode: Mode,
    dragged_selection: bool,""")
edit_android(host, "mode: Mode::Pending, hold_selects", "mode: Mode::Pending, dragged_selection: false, hold_selects")
edit_android(host, "const SLOP: f32 = 10.0;", """const SLOP: f32 = 10.0;
const SELECTION_SLOP: f32 = 4.0;""")
anchor = "                                Mode::Pending if pos.distance(g.start) > SLOP => {"
edit_android(host, anchor, """                                Mode::Select => {
                                    // Remember the entire path, including drags that return to their origin.
                                    if !g.dragged_selection && pos.distance(g.start) > SELECTION_SLOP {
                                        g.dragged_selection = true;
                                        t.drop_pointer = false;
                                        out.extend(press(g.start, egui::PointerButton::Primary, modifiers));
                                        out.push(egui::Event::PointerMoved(*pos));
                                    }
                                }
""" + anchor)
edit_android(host, "Mode::Select if ended => t.menu_at = Some(*pos),",
             """Mode::Select => {
                                    let held = ended && !g.dragged_selection && pos.distance(g.start) <= SELECTION_SLOP;
                                    t.menu_at = held.then_some(*pos);
                                },""")
edit_android(host, "                        t.fingers += 1;", """                        t.menu_at = None;
                        t.fingers += 1;""")
edit_android(host, "A held-then-selected text opens its menu (Copy, Highlight…) where it lifted.",
             "Only a stationary hold opens its menu where the finger lifted.")

# A primary press collapses the current selection. Wait for actual drag intent.
edit_android(host, """            g.mode = Mode::Select;
            t.drop_pointer = false;
            out.extend(press(g.start, egui::PointerButton::Primary, modifiers));""",
             """            g.mode = Mode::Select;
            t.drop_pointer = true;""")
edit_android(host, "if pointer_event && t.drop_pointer && t.gesture.as_ref().is_none_or(|g| g.mode != Mode::Select) {",
             "if pointer_event && t.drop_pointer {")
edit_android(host, "Held still long enough: press where the finger went down, and let the drag extend the selection.",
             "Arm selection; a stationary hold must not move the caret before the context menu.")

# Keep the title slot live while the pointer waits for a history repeat.
edit_android(ui_src + "app/frame.rs", "        if chrome_focus_live {", """        let history_key = egui::Id::new("android.history_hold");
        let history_live = ui.ctx().data(|d| d.get_temp::<crate::chrome::title_bar::HistoryHold>(history_key)).is_some();
        if history_live && (self.ui.backstage || !self.ui.quick_access_toolbar ||
            ui.input(|i| !i.focused || (!i.pointer.button_down(egui::PointerButton::Primary)
                && !i.pointer.button_released(egui::PointerButton::Primary)))) {
            ui.ctx().data_mut(|d| d.remove::<crate::chrome::title_bar::HistoryHold>(history_key));
        }
        if chrome_focus_live || history_live || ui.input(|i| i.pointer.primary_pressed()) {""")
anchor = "/// The user's Quick Access Toolbar commands, then the menu button that customizes it (#376); returns the rect they"
edit_android(title, anchor, """#[derive(Clone)]
pub(crate) struct HistoryHold {
    command: String,
    document: u64,
    next: f64,
    repeated: bool,
    stopped: bool,
}

fn history_hold(app: &mut WordApp, ui: &Ui, id: &str, response: &egui::Response, enabled: bool) {
    use craft::ui::runtime::commands::{fire, FireSource};
    if ui.is_sizing_pass() || !matches!(id, "edit.undo" | "edit.redo") { return; }
    let ctx = ui.ctx();
    let key = egui::Id::new("android.history_hold");
    let (now, down, start, pos, focused) = ctx.input(|i| (
        i.time, i.pointer.button_down(egui::PointerButton::Primary), i.pointer.primary_pressed(),
        i.pointer.interact_pos(), i.focused && i.multi_touch().is_none(),
    ));
    let inside = pos.is_some_and(|p| response.rect.contains(p) && ctx.layer_id_at(p) == Some(ui.layer_id()));
    let mut hold = ctx.data(|d| d.get_temp::<HistoryHold>(key));
    if start && down && inside && enabled && focused && response.is_pointer_button_down_on() {
        hold = Some(HistoryHold {
            command: id.to_owned(), document: app.session.document_id(), next: now + 0.45,
            repeated: false, stopped: false,
        });
    }
    let Some(mut h) = hold.filter(|h| h.command == id) else { return };
    if !down || !focused || h.document != app.session.document_id() {
        ctx.data_mut(|d| d.remove::<HistoryHold>(key));
        app.chrome.focus_tick = app.chrome.focus_tick.wrapping_add(1);
        ctx.request_repaint();
        return;
    }
    h.stopped |= !inside || !enabled || !response.is_pointer_button_down_on();
    if !h.stopped && now >= h.next {
        if fire(ctx, CommandRef::new(id), FireSource::Pointer) {
            h.repeated = true;
            h.next = now + 0.12;
        } else {
            h.stopped = true;
        }
    }
    if !h.stopped {
        ctx.request_repaint_after(std::time::Duration::from_secs_f64((h.next - now).max(0.001)));
    }
    ctx.data_mut(|d| d.insert_temp(key, h));
}

""" + anchor)
anchor = "            let enabled = qat_enabled(&ctx, app, id);"
edit_android(title, anchor, anchor + """
            // A hold already fired the requested steps. Suppress the ordinary release click.
            let released = ctx.input(|i| i.pointer.button_released(egui::PointerButton::Primary));
            let consumed = released && ctx.data(|d| d.get_temp::<HistoryHold>(egui::Id::new("android.history_hold")))
                .is_some_and(|h| h.command == *id && (h.repeated || h.stopped));""")
edit_android(title, ".glyphs(GlyphRole::Tool).enabled(enabled);", ".glyphs(GlyphRole::Tool).enabled(enabled && !consumed);")
anchor = "            let out = button.show(ui);\n            rects.push(out.response.rect);"
edit_android(title, anchor, anchor + "\n            history_hold(app, ui, id, &out.response, enabled);")

# Ordinary fields publish their final IME owner after App::ui returns.
Path(host).with_name("android_keyboard.rs").write_bytes(Path(__file__).with_name("android_keyboard.rs").read_bytes())
edit_android(host, "mod font_batch;", "mod font_batch;\nmod android_keyboard;")
anchor = "            let mut word = WordApp::new(session, Services::default()).with_host(Arc::new(host));"
edit_android(host, anchor, "            cc.egui_ctx.add_plugin(android_keyboard::Keyboard::new(android.clone()));\n" + anchor)
edit_android(host, "    ime_wanted: bool,\n", "")
edit_android(host, "                ime_wanted: false,\n", "")
edit_android(host, "The on-screen keyboard is wanted by the app; and the theme last written", "The theme last written")
anchor = '        let page = ctx.data(|d| d.get_temp::<Option<(egui::Rect, bool)>>(egui::Id::new("android.page_rect"))).flatten();'
edit_android(host, anchor, """        // Any registered scrolling body, list or popup takes priority over the page behind it.
        let page = if self.word.dialog_host_mut().is_empty() && !self.word.ui.backstage {
            ctx.data(|d| d.get_temp::<Option<(egui::Rect, bool)>>(egui::Id::unique("android.page_rect"))).flatten()
        } else {
            None
        };""")

# A toolbar click may precede the editor's focus registration by one frame.
home = ui_src + "ribbon/home.rs"
anchor = "/// The Home tab's Font box over " + chr(96) + "current" + chr(96) + ", the selection's font."
edit_android(home, anchor, """fn protect_font_field(ui: &Ui, app: &mut WordApp, field: &egui::Response) {
    if ui.is_sizing_pass() { return; }
    let ctx = ui.ctx();
    let hit = ctx.input(|i| {
        (i.pointer.primary_pressed() || (i.pointer.any_click() && i.pointer.button_released(egui::PointerButton::Primary)))
            && i.pointer.interact_pos().is_some_and(|pos| field.rect.contains(pos))
    });
    if hit && !app.ui.backstage && app.dialog_host.is_empty() && field.enabled()
        && ctx.input(|i| i.pointer.interact_pos()).is_some_and(|p|
            ctx.layer_id_at(p) == Some(ui.layer_id()) && p.x < field.rect.right() - field.rect.height()) {
        app.canvas.cancel_focus_page();
        if !craft::ui::runtime::focus::has(ctx, field.id) {
            craft::ui::runtime::focus::request(ctx, craft::ui::runtime::focus::FocusTarget::Id(field.id));
        }
        ctx.data_mut(|d| d.insert_temp(egui::Id::unique("android.font_editor"), field.id));
        ctx.data_mut(|d| d.insert_temp(egui::Id::unique("android.font_field_press"), true));
        ctx.request_repaint();
    }
}

""" + anchor)
for anchor in ["    if let Some(f) = &picked {", "    if let Some(v) = edit.events.committed()\n        && let Ok(x) = v.trim().parse::<f64>()"]:
    edit_android(home, anchor, "    protect_font_field(ui, app, &edit.response);\n" + anchor)
anchor = "        if self.ui.backstage || !self.dialog_host.is_empty() {"
edit_android(ui_src + "app/input.rs", anchor, """        if ctx.data_mut(|d| d.remove_temp::<bool>(egui::Id::unique("android.font_field_press"))).unwrap_or(false) {
            return;
        }
""" + anchor)

anchor = "    app.chrome.search = open;"
edit_android(ui_src + "chrome/search.rs", anchor, """    if app.chrome.search && !open {
        ui.ctx().data_mut(|d| d.insert_temp(egui::Id::unique("android.search_closed"), true));
    }
""" + anchor)
anchor = "                    imm.hideSoftInputFromWindow(ime.getWindowToken(), 0);"
edit_android(java, anchor, anchor + """
                    if (Build.VERSION.SDK_INT >= 30 && ime.getWindowInsetsController() != null) {
                        ime.getWindowInsetsController().hide(android.view.WindowInsets.Type.ime());
                    }""")

# Handle a Back press at the input connection before NativeActivity consumes it.
anchor = "    private class ImeLayout extends FrameLayout {"
edit_android(java, anchor, """    private boolean dismissVisibleKeyboard() {
        if (!wantKeyboard || ime == null || !keyboardVisible()) return false;
        showKeyboard(false);
        return true;
    }

    @Override public void onBackPressed() {
        if (!dismissVisibleKeyboard()) super.onBackPressed();
    }

""" + anchor + """
        private boolean handlingBack;

        @Override public boolean dispatchKeyEventPreIme(KeyEvent event) {
            if (event.getKeyCode() == KeyEvent.KEYCODE_BACK) {
                if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) {
                    handlingBack = wantKeyboard && keyboardVisible();
                }
                if (handlingBack) {
                    if (event.getAction() == KeyEvent.ACTION_UP) {
                        handlingBack = false;
                        if (!event.isCanceled()) showKeyboard(false);
                    }
                    return true;
                }
            }
            return super.dispatchKeyEventPreIme(event);
        }
""")
anchor = "                    return super.performEditorAction(actionCode);"
edit_android(java, anchor, """                    if (actionCode == EditorInfo.IME_ACTION_DONE) {
                        showKeyboard(false);
                        return true;
                    }
""" + anchor)

# Keep a single input connection across all editor handoffs.
edit_android(java, """            } else if (!shown && nativeView != null) {
                // Last resort: the way the keyboard was always shown (no clipboard strip, but it appears).
                ime.setDescendantFocusability(ViewGroup.FOCUS_AFTER_DESCENDANTS);
                nativeView.requestFocus();
                imm.showSoftInput(nativeView, 0);
            }""", "            }")
anchor = "                wantKeyboard = show;"
edit_android(java, anchor, anchor + """
                if (show && Build.VERSION.SDK_INT >= 30 && keyboardVisible()) return;""")

# Some keyboard covers also change navigation devices. Keep the native editor alive.
edit_android(manifest, "orientation|keyboardHidden|keyboard|screenSize",
             "orientation|keyboardHidden|keyboard|navigation|screenSize")
anchor = "    private boolean dismissVisibleKeyboard() {"
edit_android(java, anchor, """    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        Log.i(TAG, "configuration begin: keyboard=" + config.keyboard + " hardHidden=" +
                config.hardKeyboardHidden + " navigation=" + config.navigation + " density=" + config.densityDpi);
        super.onConfigurationChanged(config);
        Log.i(TAG, "configuration delivered");
    }

""" + anchor)

# Recovery stays on internal storage. Use a real advisory lock on Android;
# preserve retry/backoff and keep the descriptor alive for the ownership period.
edit_android("crates/engine/Cargo.toml", "[target.'cfg(target_vendor = \"apple\")'.dependencies]\nrustix =",
             "[target.'cfg(any(target_vendor = \"apple\", target_os = \"android\"))'.dependencies]\nrustix =")
recovery = "crates/engine/src/recovery/desktop.rs"
anchor = "    fn lock(&self, id: &str) -> Result<File, String> {"
edit_android(recovery, anchor, """    #[cfg(target_os = "android")]
    fn lock(&self, id: &str) -> Result<File, String> {
        use rustix::fs::{flock, FlockOperation};
        if !id_ok(id) { return Err("invalid recovery id".into()); }
        let file = private_file(&self.root.join(id).join("owner.lock"), false)
            .map_err(|e| format!("无法打开恢复副本锁文件：{e}"))?;
        for attempt in 0..=LOCK_RETRIES {
            match flock(&file, FlockOperation::NonBlockingLockExclusive) {
                Ok(()) => return Ok(file),
                Err(e) if e == rustix::io::Errno::AGAIN || e == rustix::io::Errno::INTR => {
                    if attempt == LOCK_RETRIES { break; }
                    std::thread::sleep(Duration::from_millis(10));
                }
                Err(e) => return Err(format!("无法锁定恢复副本：{}", io::Error::from(e))),
            }
        }
        Err("恢复副本正在使用中，请稍后重试".into())
    }
    #[cfg(not(target_os = "android"))]
""" + anchor)

# Only suggest a location. Keep the current folder grant until the user confirms another.
anchor = "                    startActivityForResult(intent, REQ_PICK_FOLDER);"
edit_android(java, anchor, """                    if (docTreeUri == null) {
                        File docs = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS);
                        File target = new File(docs, "WordCraft");
                        boolean ready = target.isDirectory() || (allFilesAccess() && target.mkdirs());
                        String folder = ready ? "primary:Documents/WordCraft" : "primary:Documents";
                        intent.putExtra(android.provider.DocumentsContract.EXTRA_INITIAL_URI,
                            android.provider.DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", folder));
                        fontNotice(ready ? "请选择 Documents/WordCraft 作为文档目录" :
                            "请在 Documents 中新建或打开 WordCraft 文件夹，然后选择该文件夹");
                    }
""" + anchor)

# The Close command is dispatched after painting the menu. Retain that frame
# until close_document succeeds, even when the user needs a save prompt.
backstage = ui_src + "backstage.rs"
edit_android(backstage, "        let _ = menu_button(name, crate::icons::id(icon))",
             "        let item = menu_button(name, crate::icons::id(icon))")
anchor = """            .selected(current == id)
            .enabled(on)
            .show(ui);"""
edit_android(backstage, anchor, anchor + """
        if id == "close" && clicked(&item) {
            ui.ctx().data_mut(|d| d.insert_temp(egui::Id::unique("android.close_document"), true));
        }""")
anchor = """        self.close_shown_document()?;
        self.recovery_seen = true;"""
edit_android(ui_src + "app/files.rs", anchor, """        let closing = self.backstage_state.close_frame.take();
""" + anchor + """
        if let Some(mut frame) = closing {
            frame.start = -1.0;
            self.backstage_state.departure = Some(frame);
        }""")

# Called both on returning from the first grant and on launches with access.
# Ensure the default folder exists even with no previous documents to migrate.
anchor = "    public String migrateDocuments() {"
edit_android(java, anchor, anchor + """
        if (allFilesAccess() && docTreeUri == null) {
            File docs = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS);
            File target = new File(docs, "WordCraft");
            if (!target.isDirectory() && !target.mkdirs() && !target.isDirectory()) {
                Log.w(TAG, "Cannot create Documents/WordCraft");
                fontNotice("无法创建 Documents/WordCraft，请检查存储空间或选择其他文档目录");
            }
        }""")

# Default documents follow Android storage access. Do not touch manually selected SAF trees.
anchor = """        File dir = allFilesAccess()
            ? new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS), "WordCraft")
            : new File(getFilesDir(), "documents");
        if (!dir.isDirectory() && !dir.mkdirs()) {
            dir = new File(getFilesDir(), "documents");
            dir.mkdirs();
        }
        return dir;"""
edit_android(java, anchor, """        if (allFilesAccess()) {
            File shared = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS), "WordCraft");
            if (shared.isDirectory() || shared.mkdirs()) return shared;
        }
        File base = getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS);
        if (base != null) {
            File scoped = new File(base, "WordCraft");
            if (scoped.isDirectory() || scoped.mkdirs()) return scoped;
        }
        // External storage is temporarily unavailable.
        File internal = new File(getFilesDir(), "documents");
        internal.mkdirs();
        return internal;""")
anchor = '            File from = new File(getFilesDir(), "documents");'
edit_android(java, anchor, """            if (docTreeUri != null || !allFilesAccess()) return "0";
            // Existing Android/data files retain their paths and recent-document links.
""" + anchor)

# Android File menu: route swipes only in the content pane, not the navigation rail.
anchor = '    if clicked(&menu_button("About", IconId::new("railAbout")).id_salt("backstage-about").show(ui)) {'
edit_android(backstage, anchor, """    if clicked(&menu_button("导出日志", IconId::new("railExport")).id_salt("android-log").show(ui)) {
        ui.ctx().data_mut(|d| d.insert_temp(egui::Id::new("android.share_log"), true));
    }
""" + anchor)
pages = ui_src + "backstage/pages.rs"
edit_android(pages, """    #[cfg(all(unix, not(target_os = "macos"), not(target_arch = "wasm32")))]
    if clicked(&Button::new(label("Browse in WordCraft…")).id_salt("save-as-browse-own").show(ui)) {
        let _ = app.run("ui.fileBrowser", json!({"purpose": "save"}));
    }""", "    // AndroidFiles handles both requests through the same system picker.")
edit_android(pages, 'label("Save a copy in another format. Printing goes through a PDF you can print from any viewer.")',
             '"选择格式，通过系统分享导出的副本。"')

provider.with_name("CraftExport.java").write_bytes(Path(__file__).with_name("CraftExport.java").read_bytes())
edit_android(manifest, "</application>", """    <provider android:name="ai.storyteller.wordcraft.CraftExport"
            android:authorities="ai.storyteller.wordcraft.android.exports"
            android:exported="false" android:grantUriPermissions="true" />
    </application>""")
anchor = "    public void shareLog() {"
edit_android(java, anchor, """    public void deliverExport(String path, boolean print) {
        CraftExport.deliver(this, path, print);
    }

""" + anchor)
anchor = "        open_links(ui.ctx(), &self.android);"
edit_android(host, anchor, """        if ui.ctx().data_mut(|d| d.remove_temp::<bool>(egui::Id::new("android.share_log"))).unwrap_or(false) {
            let _ = with_activity(&self.android, |env, activity| {
                env.call_method(activity, "shareLog", "()V", &[])?;
                Ok(())
            });
        }
        if let Some((path, print)) = ui.ctx().data_mut(|d| d.remove_temp::<(String, bool)>(egui::Id::new("android.deliver"))) {
            let _ = with_activity(&self.android, |env, activity| {
                let path = env.new_string(path)?;
                env.call_method(activity, "deliverExport", "(Ljava/lang/String;Z)V",
                    &[JValue::from(&path), JValue::Bool(u8::from(print))])?;
                Ok(())
            });
        }
""" + anchor)
printing = ui_src + "print_page.rs"
anchor = "pub(crate) fn print_requested(app: &mut WordApp, _ctx: &egui::Context) {"
edit_android(printing, anchor, anchor + """
    if app.services.print.is_none() {
        android_output(app, _ctx, None);
        return;
    }""")
anchor = '    if can_print && clicked(&Button::new(tl!("Print")).variant(Variant::PRIMARY).enabled(ready).id_salt("print").show(ui)) {'
edit_android(printing, anchor, """    if !can_print && clicked(&Button::new(tl!("Print")).variant(Variant::PRIMARY).id_salt("android-print").show(ui)) {
        android_output(app, ui.ctx(), None);
    }
""" + anchor)
edit_android(printing, "            app.export_dialog(ext);", """            if app.ui.backstage_page == "export" {
                android_output(app, ui.ctx(), Some(ext));
            } else {
                app.export_dialog(ext);
            }""")
anchor = '        if clicked(&Button::new(tl!("Browse in WordCraft…")).id_salt("browse").sizing(Sizing::FillWidth).align(HAlign::Start).show(ui)) {'
edit_android(printing, anchor, anchor.replace("if clicked", 'if app.ui.backstage_page != "export" && clicked'))
anchor = "pub fn export_formats(app: &mut WordApp, ui: &mut Ui) {"
edit_android(printing, anchor, r"""fn android_output(app: &mut WordApp, ctx: &egui::Context, format: Option<&str>) {
    use crate::file_dialogs::AfterPick;
    let result = (|| -> Result<String, String> {
        let root = std::path::PathBuf::from(std::env::var_os("XDG_CACHE_HOME").ok_or("无法访问应用缓存")?).join("outgoing");
        let now = std::time::SystemTime::now();
        std::fs::create_dir_all(&root).map_err(|e| e.to_string())?;
        if let Ok(entries) = std::fs::read_dir(&root) {
            for entry in entries.flatten() {
                if entry.file_name().to_string_lossy().parse::<u128>().is_ok()
                    && entry.file_type().is_ok_and(|t| t.is_dir())
                    && entry.metadata().and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok()).is_some_and(|age| age.as_secs() > 86400) {
                    let _ = std::fs::remove_dir_all(entry.path());
                }
            }
        }
        let dir = root.join(now.duration_since(std::time::UNIX_EPOCH).map_err(|e| e.to_string())?.as_nanos().to_string());
        std::fs::create_dir(&dir).map_err(|e| e.to_string())?;
        let stem: String = app.title_stem().chars().filter(|c| !c.is_control() && !matches!(*c, '/' | '\\')).take(56).collect();
        let stem = if stem.is_empty() { "WordCraft" } else { stem.as_str() };
        let ext = export_file_ext(format.unwrap_or("pdf"));
        let path = dir.join(format!("{stem}.{ext}")).to_string_lossy().into_owned();
        let after = match format {
            Some(ext) => AfterPick::Export { ext: ext.to_string() },
            None => AfterPick::PrintPdf { settings: app.print.settings.params() },
        };
        app.finish_pick(after, Some(path.clone()))?;
        if !std::path::Path::new(&path).is_file() { return Err("未生成导出文件".into()); }
        Ok(path)
    })();
    match result {
        Ok(path) => {
            app.export_error.clear();
            ctx.data_mut(|d| d.insert_temp(egui::Id::new("android.deliver"), (path, format.is_none())));
        }
        Err(e) => app.export_error = e,
    }
}

""" + anchor)

# Record only counts, never document names or the recovery contents.
anchor = '                      Process process = Runtime.getRuntime().exec(new String[] {"logcat"'.lstrip()
edit_android(java, anchor, """File recoveryRoot = new File(getFilesDir(), "config/recovery");
                      File[] records = recoveryRoot.listFiles();
                      int snapshots = 0;
                      if (records != null) for (File record : records) {
                          String[] names = record.list();
                          if (names != null) for (String name : names)
                              if (name.startsWith("snapshot-") && name.endsWith(".json")) snapshots++;
                      }
                      text.append("Recovery snapshots: ").append(records == null ? "unavailable" : String.valueOf(snapshots)).append((char)10);
                      """ + anchor)

# Only the worker inventory confirms a completed snapshot. A slot ID alone
# is assigned when queuing the write, before any bytes have reached disk.
anchor = "    pub fn recovery_ready(&self) -> bool {"
edit_android("crates/engine/src/recovery.rs", anchor, """    pub fn android_recovery_status(&self) -> String {
        let Some(r) = &self.recovery else { return "自动恢复未启动".into() };
        if self.password.is_some() { return "当前文档已加密，不生成恢复副本".into(); }
        if r.error.is_some() { return "自动恢复遇到错误，请先手动保存文档".into(); }
        if !r.ready { return "正在检查恢复副本…".into(); }
        if !self.dirty { return "自动恢复已就绪，当前文档没有未保存的改动".into(); }
        let slot = &self.recovery_slot;
        if let Some(copy) = r.documents.iter().find(|d| Some(&d.id) == slot.id.as_ref()) {
            let state = if r.busy || slot.revision != Some(self.rev()) {
                "已有恢复副本，最新改动待确认"
            } else {
                "当前文档的恢复副本已写入"
            };
            return format!("{state} · {}", copy.saved_at);
        }
        if r.busy { return "自动恢复处理中，尚未确认写入".into(); }
        "等待生成当前文档的恢复副本".into()
    }

""" + anchor)
anchor = '    heading(ui, "Recover documents");'
edit_android(pages, anchor, anchor + """
    if app.has_document() {
        let _ = Text::new(app.session.android_recovery_status()).show(ui);
    }
    let _ = Text::new("未加密文档有未保存的改动时，约每 10 秒检查一次。下方只列出可恢复的历史副本。").show(ui);""")
edit_android(pages, 'Text::new(label("No recovery copies."))', 'Text::new("暂无需要恢复的历史副本")')

# Resolve the scroll owner once on touch-down. Keep wheel routing at that position through lift.
Path(host).with_name("inertia.rs").write_bytes(Path(__file__).with_name("inertia.rs").read_bytes())
edit_android(host, "mod font_batch;", "mod font_batch;\nmod inertia;")
edit_android(host, "struct Touch {", """struct Touch {
    motion: inertia::Motion,
    coast_at: Option<egui::Pos2>,
    scroll_owner: Option<egui::Id>,
    braking: bool,""")
anchor = "        let t = &mut self.touch;"
edit_android(host, anchor, """        let route_key = egui::Id::new("android.touch_wheel_at");
        ctx.data_mut(|d| { d.remove::<egui::Pos2>(route_key); });
        let route = |at: egui::Pos2, owner: Option<egui::Id>| {
            if owner == Some(egui::Id::new("android.document_scroll")) {
                egui::Event::PointerMoved(at)
            } else {
                // Feed the wheel splitter without hovering the row under the finger.
                ctx.data_mut(|d| d.insert_temp(route_key, at));
                egui::Event::PointerGone
            }
        };
        let target_at = |at: egui::Pos2| {
            let (region, covered) = craft::ui::runtime::wheel::android_scroll_region(ctx, at);
            if let Some(id) = region {
                Some((id, false))
            } else if !covered {
                page.filter(|(rect, _)| rect.contains(at)).map(|(_, hold)| (egui::Id::new("android.document_scroll"), hold))
            } else {
                None
            }
        };
""" + anchor)
anchor = "        for event in std::mem::take(&mut raw.events) {"
edit_android(host, anchor, """        if t.motion.moving() {
            let pressed = raw.events.iter().any(|e| matches!(e,
                egui::Event::Touch { phase: egui::TouchPhase::Start, .. }));
            let other_input = raw.events.iter().any(|e| matches!(e,
                egui::Event::Key { .. } | egui::Event::Text(_) | egui::Event::MouseWheel { .. }
                | egui::Event::PointerButton { pressed: true, .. } | egui::Event::PointerMoved(_)));
            let anchor = t.coast_at.filter(|p| raw.focused && target_at(*p).is_some_and(|(id,_)| Some(id) == t.scroll_owner));
            if pressed || other_input || anchor.is_none() || t.fingers != 0 {
                t.motion = Default::default();
                t.braking = pressed && raw.focused;
                t.coast_at = None;
                out.push(egui::Event::PointerGone);
            } else if let Some(pos) = anchor {
                let (x, y) = t.motion.step(now);
                if x != 0.0 || y != 0.0 {
                    out.push(route(pos, t.scroll_owner));
                    out.push(wheel(egui::vec2(x, y), egui::TouchPhase::Move, modifiers));
                }
                if t.motion.moving() {
                    ctx.request_repaint();
                } else {
                    t.coast_at = None;
                    out.push(egui::Event::PointerGone);
                }
            }
        }
""" + anchor)
anchor = "                        t.fingers += 1;"
edit_android(host, anchor, anchor + """
                        t.motion.begin(now, pos.x, pos.y);
                        let target = (t.fingers == 1).then(|| target_at(*pos)).flatten();
                        t.scroll_owner = target.map(|(id,_)| id);
                        if target.is_none() { t.braking = false; }""")
anchor = "                                    g.mode = Mode::Scroll;"
edit_android(host, anchor, anchor + """
                                    t.braking = false;
                                    t.motion.record(now, pos.x, pos.y);""")
anchor = "                                    out.push(wheel(*pos - g.last, egui::TouchPhase::Move, modifiers));"
edit_android(host, anchor, """                                    if *pos != g.last { t.motion.record(now, pos.x, pos.y); }
""" + anchor)
edit_android(host, "                                Mode::Pending if ended => {", """                                Mode::Pending if t.braking => { t.braking = false; }
                                Mode::Pending if ended => {""")
anchor = "                                    out.push(wheel(egui::Vec2::ZERO, egui::TouchPhase::End, modifiers));"
edit_android(host, anchor, """                                    if raw.focused {
                                        // A synthetic End starts the desktop glide too. Own the lift here.
                                        if ended && t.fingers == 0 && target_at(g.start).is_some_and(|(id,_)| Some(id) == t.scroll_owner) {
                                            t.motion.lift(now);
                                            if t.motion.moving() {
                                                t.coast_at = Some(g.start);
                                                ctx.request_repaint();
                                            }
                                        }
                                    } else {
                                        out.push(wheel(egui::Vec2::ZERO, egui::TouchPhase::End, modifiers));
                                    }""")
edit_android(host, "            g.mode = Mode::Select;", "            t.braking = false;\n            g.mode = Mode::Select;")

edit_android(host, ".then(|| page.filter(|(rect, _)| rect.contains(*pos)))", ".then_some(target)")
for before in ("// egui scrolls the area under the pointer: say where the finger is.", "Mode::Scroll => {"):
    edit_android(host, before + "\n                                    out.push(egui::Event::PointerMoved(*pos));",
                 before if before.startswith("Mode") else "// Route the full gesture to its initial location.")
for delta in ("g.start", "g.last"):
    anchor = "                                    out.push(wheel(*pos - " + delta
    # The finger may leave a short list. Keep its original viewport under the synthetic wheel.
    edit_android(host, anchor, "                                    out.push(route(g.start, t.scroll_owner));\n" + anchor)
edit_android(host, '''                                    tap = Some(*pos);
                                    t.tapped = true;''', '''                                    if t.scroll_owner == Some(egui::Id::new("android.document_scroll")) {
                                        tap = Some(*pos);
                                    }
                                    t.tapped = true;''')

# A coalesced up outside the tap radius must not choose a different row.
edit_android(host, "Mode::Pending if ended => {", "Mode::Pending if ended && pos.distance(g.start) <= SLOP => {")

# Resolve System from the startup sample without changing the saved preference.
edit_android(ui_src + "app.rs", ".mode(self.ui.theme.mode())", """.mode(match self.ui.theme.mode() {
                craft::theme::ModeChoice::System => match self.ctx.as_ref().and_then(|ctx|
                    ctx.data(|d| d.get_temp::<bool>(egui::Id::new("android.system_dark")))) {
                    Some(true) => craft::theme::ModeChoice::Dark,
                    Some(false) => craft::theme::ModeChoice::Light,
                    None => craft::theme::ModeChoice::System,
                },
                mode => mode,
            })""")
edit_android(ui_src + "app.rs", "pub(crate) fn ui_is_dark(&self)", "pub fn ui_is_dark(&self)")
edit_android(host, "    dark_read: Instant,\n", "")
edit_android(host, "                dark_read: Instant::now().checked_sub(Duration::from_secs(5)).unwrap_or_else(Instant::now),\n", "")
edit_android(host, """        // Android's window library says nothing about the system's light/dark choice, so ask the activity
        // (about once a second, and straight away at start). "Use system setting" then follows it live.
        if self.dark.is_none() || self.dark_read.elapsed() >= Duration::from_secs(1) {
            self.dark_read = Instant::now();""", """        if self.dark.is_none() {""")
edit_android(host, "                self.dark = Some(dark);", """                self.dark = Some(dark);
                ctx.data_mut(|d| d.insert_temp(egui::Id::new("android.system_dark"), dark));""")
edit_android(host, "    last_theme: String,", """    last_bar: Option<bool>,
    last_rail: Option<(i32, i32, i32)>,
    last_theme: String,""")
edit_android(host, "                last_theme: String::new(),", """                last_bar: None,
                last_rail: None,
                last_theme: String::new(),""")
anchor = "        self.word.ui(ui);"
edit_android(host, anchor, """        let rail_key = egui::Id::new("android.rail_bar");
        if !self.word.ui.backstage {
            ui.ctx().data_mut(|d| d.remove::<(f32, f32, egui::Color32)>(rail_key));
        }
""" + anchor + """
        let dark = self.word.ui_is_dark();
        let ctx = ui.ctx();
        // A cached File page may not emit new paint entries on every pass.
        let rail = ctx.data(|d| d.get_temp::<(f32, f32, egui::Color32)>(rail_key));
        if self.last_bar != Some(dark) {
            if with_activity(&self.android, |env, activity| {
                env.call_method(activity, "setBarTheme", "(Z)V", &[JValue::Bool(u8::from(dark))])?;
                Ok(())
            }).is_some() {
                self.last_bar = Some(dark);
                ctx.request_repaint();
            }
        }
        let scale = ctx.pixels_per_point();
        let pixels = rail.map(|(l, r, c)| ((l * scale).round() as i32, (r * scale).round() as i32,
            i32::from_be_bytes([255, c.r(), c.g(), c.b()]))).unwrap_or_default();
        if self.last_rail != Some(pixels) {
            if with_activity(&self.android, |env, activity| {
                env.call_method(activity, "setRailPixels", "(III)V", &[JValue::Int(pixels.0),
                    JValue::Int(pixels.1), JValue::Int(pixels.2)])?;
                Ok(())
            }).is_some() {
                self.last_rail = Some(pixels);
            }
        }""")
