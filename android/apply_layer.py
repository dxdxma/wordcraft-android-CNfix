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
anchor = "    rects.push(out.response.rect);\n    super::union(rects)\n}"
edit_android(title, anchor, """    rects.push(out.response.rect);
    #[cfg(target_os = "android")]
    {
        ui.add_space(6.0);
        let exit = ui.add_sized([32.0, 32.0], egui::Button::new(egui::RichText::new("×").size(22.0)).frame(false))
            .on_hover_text("退出 WordCraft");
        rects.push(exit.rect);
        if exit.clicked() {
            let _ = app.run("ui.quit", json!({}));
        }
    }
    super::union(rects)
}""")
# ui.quit checks all open documents. Only an approved quit can finish the task.
host = "apps/wordcraft-android/src/lib.rs"
anchor = "        self.word.logic(ctx);"
edit_android(host, anchor, anchor + """
        if self.word.quit_requested && self.word.close_requested() {
            let due = Instant::now().checked_sub(Duration::from_secs(10)).unwrap_or_else(Instant::now);
            self.last_check = due;
            self.recents_checked = due;
            self.save_prefs();
            self.sync_recents();
            let posted = with_activity(&self.android, |env, activity| {
                env.call_method(activity, "finishApprovedQuit", "()V", &[])?;
                Ok(())
            });
            if posted.is_some() {
                return;
            }
            self.word.quit_requested = false;
            log::error!("Failed to post Android quit");
        }""")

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

# Keep the font provider independent of the single-use native event loop.
activity = "ai.storyteller.wordcraft.WordCraftActivity"
anchor = f'<activity android:name="{activity}"'
edit_android(manifest, anchor, anchor + ' android:process=":editor"')
java = provider.with_name("WordCraftActivity.java")
edit_android(java, "        super.onCreate(state);", """        synchronized (editorLock) { activeEditor = editorToken; }
        super.onCreate(state);""")
anchor = "public class WordCraftActivity extends NativeActivity {"
edit_android(java, anchor, anchor + """
    private boolean approvedQuit;
    private static final Object editorLock = new Object();
    private static Object activeEditor;
    private final Object editorToken = new Object();

    private void retireEditor() {
        synchronized (editorLock) {
            if (activeEditor == editorToken) {
                android.os.Process.killProcess(android.os.Process.myPid());
            }
        }
    }

    public void finishApprovedQuit() {
        runOnUiThread(() -> {
            if (approvedQuit || isFinishing() || isDestroyed()) return;
            approvedQuit = true;
            finishAndRemoveTask();
            if (!isFinishing()) {
                approvedQuit = false;
                return;
            }
            // NativeActivity can block its UI thread waiting for the render loop
            // during pause, stop or destroy. Do not schedule this on that thread.
            Thread cleanup = new Thread(() -> {
                android.os.SystemClock.sleep(750);
                retireEditor();
            }, "WordCraft-quit");
            cleanup.setDaemon(true);
            cleanup.start();
        });
    }

    @Override public void onDestroy() {
        boolean endEditor = approvedQuit && isFinishing() && !isChangingConfigurations();
        super.onDestroy();
        if (endEditor) retireEditor();
    }
""")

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
