<p align="center"><b>This Android port is a Vibe Coding project programmed by Codex 6.3.</b><br>
<a href="README.zh-CN.md">简体中文</a> · English</p>

<p align="center">
  <img src="assets/app-icon/hicolor/256x256/apps/ai.storyteller.wordcraft.png" width="100" height="100" alt="WordCraft app icon">
</p>

<h1 align="center">WordCraft for Android</h1>

<p align="center">
  A community port for Android tablets with improved Chinese typography, font management, and editing with touch and mouse.
</p>

<p align="center">
  <a href="https://github.com/dxdxma/wordcraft-android-CNfix/releases/latest">Download APK</a> ·
  <a href="#font-management">Font management</a> ·
  <a href="https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated/android">Android patches</a> ·
  <a href="https://github.com/storytold/wordcraft">Upstream WordCraft</a>
</p>

[WordCraft](https://github.com/storytold/wordcraft) is an open-source word processor written in Rust by the ArtCraft team. It reads and writes DOCX files and supports styles, tables, comments, tracked changes, and citations. This port brings the ribbon and desktop editing workflow to Android tablets with touch, keyboard, and mouse support.

This community test build has its own release schedule. The features below describe the Android branch. Check the commit for your build to see which changes it includes. Input methods, system fonts, and multi-window behavior can vary by device.

## Download and installation

Download the ARM64 APK from **Assets** on the [latest release page](https://github.com/dxdxma/wordcraft-android-CNfix/releases/latest). For development builds, follow these steps.

1. Open [WordCraft Android builds](https://github.com/dxdxma/wordcraft-android-CNfix/actions/workflows/android-smoke-build.yml?query=branch%3Aandroid-integrated) and select the latest run with a green check mark.
2. Sign in to GitHub. Under **Artifacts**, download `WordCraft-Android-<number>`, extract it, and install `WordCraft-Android-<number>-arm64-v8a.apk`. Skip `signing-input`, which is for the signing job.
3. On first installation, follow the Android prompts to allow installation. Save your documents before updating. Current builds use a fixed test certificate, so newer builds with the same package name and signature can update the app in place.

| Item | Current configuration |
| --- | --- |
| Requirements | Android 9 (API 28) or later, ARM64, OpenGL ES 3.0 |
| Package name | `ai.storyteller.wordcraft.android` |
| Version | `build-<number>`, matching the GitHub Actions run number |
| Actions artifact retention | Signed APK artifacts are available for 14 days |

Android may reject an update if an older test build used a different certificate. **Back up your documents, original font files, and any other data you want to keep before uninstalling.** Uninstalling removes app-private files.

## Android improvements

### Chinese display and input

| Feature | Details |
| --- | --- |
| **Interface languages** | New Android builds include English and every available WordCraft translation, including Simplified and Traditional Chinese. The build checks each catalog in the APK. Some translations are incomplete. |
| **Chinese system fonts** | The interface, title-bar filename field, and document text can use Chinese fonts installed on the device. This reduces missing characters and placeholder boxes. Bold Chinese text uses the corresponding weight when the device provides it. |
| **Chinese input and keyboard dismissal** | The input connection handles single characters, continuous Chinese input, and pasting. Tapping an editor opens the keyboard according to focus. A timer that could reopen the keyboard after dismissal has been removed. |

### Touch, mouse, and editing

| Feature | Details |
| --- | --- |
| **Touch selection** | Swipe to scroll. Press and hold, then drag to select text. Lifting your finger keeps the selection. Hold still to open the context menu. |
| **Mouse controls** | The app handles mouse buttons, movement, and wheel events separately. Drag with the left button to select text and right-click to open the menu. Layering adjustments reduce duplicate toolbars and shadows over the menu. |
| **Adjustable scrolling** | The touchpad speed under **Options → Advanced → Scrolling** also controls finger scrolling in Android documents. The default is Super Slow (1×). Slow (2×), Normal (4×), and Fast (8×) are also available. Existing preferences are preserved. The mouse wheel has a separate setting. |
| **Repeat Undo and Redo** | Tap a button on the Quick Access Toolbar for one step or hold it to repeat. Repetition starts after about 450 ms and continues every 120 ms until you release, move off the button, or reach the end of the history. |

### Interface and windows

| Feature | Details |
| --- | --- |
| **File sidebar animation** | Opening File animates the start screen even when no document is open. On return, the blue sidebar slides left and the other elements fade out. Toggle this under **Options → Advanced → Animations → File sidebar animation**. The global animation setting also applies. |
| **Title bar and ribbon alignment** | The Follow button has been removed. Share has extra space above, below, and to the right. The avatar sits farther from Search and aligns with the center of Share. The right edge of Search aligns with the right edge of Editing. |
| **Search suggestions** | Tap the text area or the magnifying glass to see command suggestions. Narrow windows use a compact search control. |
| **System window controls** | Split-screen and freeform windows use system bars. The device determines which window buttons appear. There is no additional in-app exit button. |
| **Android files and clipboard** | WordCraft uses the Android file picker, save flow, and clipboard. Save important work before closing a window with the system controls. |

## Font management

Open **File → Options → Fonts**. By default, the page lists only imported fonts. Turn on **Show system fonts** to see the full list. Search by name, filter by **Disabled only**, enable or disable individual fonts, or choose **Enable all**. Counts, filters, and actions appear on separate rows.

**Disabling a font affects existing documents.** The font disappears from the picker, and text that uses it displays in a substitute font. Line and page breaks may change. Re-enable the font to restore it. Hiding system fonts from the list leaves them enabled.

### Add a single font

Choose **Import fonts or font archive…** and select a font file. It becomes available as soon as you confirm, and the picker refreshes. Supported formats include TTF, OTF, TTC, OTC, WOFF, and WOFF2. For TTF and OTF files, you can also choose **Open with → WordCraft** in your Android file manager.

### Import a ZIP archive

1. Select a ZIP file. Progress appears beside the import button. WordCraft scans subfolders in the background, validates fonts, and counts duplicate, invalid, and unsupported files. It skips nested ZIP archives.
2. The confirmation dialog lists eligible files, face names, paths, and sizes. All files are selected by default. Clear any you want to skip. Font collections are selected as whole files.
3. If your selection and pending imports together exceed **20 files or 64 MiB**, WordCraft asks for confirmation again. Cancel returns to the list with your selections intact.
4. A banner confirms that the files have been staged. **Batch imports take effect the next time WordCraft starts from scratch.** This avoids reflowing the current document for every font. Switching away and back may leave the same process running.

Select only the fonts you need. Larger collections can increase startup time and memory use. Each file and each decoded font is limited to 50 MiB. ZIP archives can contain up to 10,000 entries and be up to 512 MiB. Expanded scan data and pending fonts each have a separate 512 MiB limit. You can install up to 1,000 user font files.

### Font storage and sharing

WordCraft stores installed fonts in the app-private directory `files/fonts` and pending imports in `files/pending-fonts`. Compatible apps signed with the same certificate and granted the signature permission can read installed fonts through `content://ai.storyteller.wordcraft.android.fonts/fonts`. WordCraft provides this read-only interface, so uninstalling WordCraft removes access through it. Keep your original files and follow each font’s license.

## Development and builds

Android changes live on the [android-integrated branch](https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated). Pushes to that branch trigger the [GitHub Actions workflow](https://github.com/dxdxma/wordcraft-android-CNfix/blob/android-integrated/.github/workflows/android-smoke-build.yml).

Each build takes the current [upstream main branch](https://github.com/storytold/wordcraft/tree/main), applies a pinned [CraftWord Android layer](https://github.com/HansaraKehan/CraftWord/tree/7a05f1478fa7869bbf6fce3ca3ead3de1cbb8b1a), and adds this project’s patches. Maintaining the patches separately avoids manually merging the entire port into upstream. Changes to upstream interfaces may still require patch updates.

| Files in [android/](https://github.com/dxdxma/wordcraft-android-CNfix/tree/android-integrated/android) | Purpose |
| --- | --- |
| `host.patch`, `apply_layer.py` | Android host, file access, input, gestures, windows, and settings |
| `interface.patch`, `widgets.patch` | Title bar, ribbon, sidebar animation, search, and pop-up menus |
| `system-fonts.patch`, `font-options.patch` | Chinese fonts, font preferences, disabling fonts, and substitution |
| `font_batch.rs`, `font_batch.java.inc` | ZIP scanning, selection, confirmation, staging, and loading at startup |
| `CraftFonts.java` | Read-only font access for apps signed with the same certificate |

The workflow caches the Android NDK, Rust toolchain, dependencies, and workspace build outputs. Changed components still need to compile after a cache hit. Building and signing run in separate jobs. Signing credentials stay outside the source tree. Use your own signing configuration for personal builds.

## Testing and feedback

Include the build number, device model, Android version, input method, and steps to reproduce the issue. For font issues, include the font name and format. For layout issues, use a sample document without sensitive information.

Testing priorities include keyboard dismissal across input methods, touch selection, repeated Undo and Redo, startup time with large font archives, and multi-window behavior. Drawing tools, stylus support, inertial scrolling, and the undo history list still need work.

## Credits and licensing

Thanks to [ArtCraft / WordCraft](https://github.com/storytold/wordcraft), [HansaraKehan / CraftWord](https://github.com/HansaraKehan/CraftWord), upstream translators, and the open-source community. See the [original WordCraft README](https://github.com/storytold/wordcraft/blob/main/README.md) for the upstream project overview. The repository includes the [MIT](LICENSE-MIT) and [Apache-2.0](LICENSE-APACHE) licenses. Third-party components and fonts are subject to their respective licenses.
