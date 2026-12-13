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

# Reuse only the mouse adapter from CraftWord. Retain the upstream keyboard and IME code.
adapter = (vendor / "mod.rs").read_text()
start = adapter.index("                let pointer = motion_event.pointers().next();")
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
edit_android(java, """        if (focused) {
            getWindow().getDecorView().setSystemUiVisibility(""", """        if (focused) updateWindowChrome(isInMultiWindowMode());
    }

    @Override public void onMultiWindowModeChanged(boolean multi, android.content.res.Configuration config) {
        super.onMultiWindowModeChanged(multi, config);
        updateWindowChrome(multi);
    }

    private void updateWindowChrome(boolean multi) {
        View decor = getWindow().getDecorView();
        if (multi) {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
            decor.setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.view.WindowInsetsController controller = getWindow().getInsetsController();
                if (controller != null) controller.show(android.view.WindowInsets.Type.systemBars());
            }
            decor.requestApplyInsets();
        } else {
            getWindow().getDecorView().setSystemUiVisibility(""")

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
