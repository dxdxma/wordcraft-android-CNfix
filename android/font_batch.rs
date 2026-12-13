use super::{AndroidApp, JValue, with_activity};
use std::{collections::HashSet, fs, io::Read, path::Path};
use wordcraft_fonts::{FontDb, MAX_FONT_FILE_BYTES};

fn notify(app: &AndroidApp, method: &str, body: &str) {
    let _ = with_activity(app, |env, activity| {
        let text = env.new_string(body)?;
        env.call_method(activity, method, "(Ljava/lang/String;)V", &[JValue::from(&text)])?;
        Ok(())
    });
}

pub(super) fn start(app: AndroidApp, path: String) {
    let worker = app.clone();
    let started = std::thread::Builder::new().name("font-scan".into()).spawn(move || {
        let source = Path::new(&path);
        let result = scan(&worker, source);
        let _ = fs::remove_file(source);
        match result {
            Ok(rows) => notify(&worker, "fontChoices", &rows),
            Err(message) => notify(&worker, "finishFontScan", message),
        }
    });
    if started.is_err() { notify(&app, "finishFontScan", "无法启动扫描"); }
}

fn scan(app: &AndroidApp, source: &Path) -> Result<String, &'static str> {
    let dir = source.parent().ok_or("缓存目录不可用")?;
    let db = FontDb::global();
    let root = db.user_font_dir().ok_or("字体目录不可用")?;
    let pending = root.with_file_name("pending-fonts");
    let mut known = HashSet::<(String, String)>::new();
    let mut pending_count = 0;
    let mut pending_size = 0u64;
    if let Ok(batches) = fs::read_dir(pending) {
        for batch in batches.flatten() {
            if let Ok(data) = fs::read(batch.path().join("index.json"))
                && let Ok(rows) = serde_json::from_slice::<Vec<serde_json::Value>>(&data)
            {
                for row in rows {
                    pending_count += 1;
                    pending_size += row["size"].as_u64().unwrap_or(0);
                    if let Ok(keys) = serde_json::from_value::<Vec<(String,String)>>(row["keys"].clone()) {
                        known.extend(keys);
                    }
                }
            }
        }
    }
    let mut zip = zip::ZipArchive::new(fs::File::open(source).map_err(|_| "无法读取压缩包")?)
        .map_err(|_| "无法读取 ZIP 文件，请检查压缩格式")?;
    if zip.len() > 10000 { return Err("压缩包超过 10000 项，请拆包后导入"); }
    let candidates: Vec<_> = zip.file_names().enumerate().filter_map(|(i, name)| {
        let leaf = name.rsplit(['/', '\\']).next()?;
        (wordcraft_fonts::is_font_file_name(leaf) && !leaf.starts_with("._") && !name.starts_with("__MACOSX/")).then_some(i)
    }).collect();
    if candidates.is_empty() { return Err("压缩包中没有找到支持的字体"); }
    let mut rows = Vec::new();
    let mut skipped = 0;
    let mut duplicate = 0;
    let mut budget = 512usize << 20;
    let mut last = std::time::Instant::now();
    for (at, i) in candidates.iter().enumerate() {
        if at == 0 || last.elapsed().as_millis() >= 75 {
            notify(app, "fontProgress", &format!("正在扫描 {}/{}", at + 1, candidates.len()));
            last = std::time::Instant::now();
        }
        let Ok(entry) = zip.by_index(*i) else { skipped += 1; continue };
        if entry.size() > MAX_FONT_FILE_BYTES as u64 { skipped += 1; continue; }
        let label: String = entry.name().chars().filter(|c| !c.is_control()).take(160).collect();
        let mut raw = Vec::new();
        if entry.take(MAX_FONT_FILE_BYTES as u64 + 1).read_to_end(&mut raw).is_err() || raw.len() > MAX_FONT_FILE_BYTES {
            skipped += 1;
            continue;
        }
        let Ok(sfnt) = wordcraft_fonts::decode_font_file(&raw) else { skipped += 1; continue };
        drop(raw);
        if sfnt.len() > MAX_FONT_FILE_BYTES { skipped += 1; continue; }
        budget = budget.checked_sub(sfnt.len()).ok_or("字体展开后超过 512 MiB，请拆包后导入")?;
        let Ok((file, faces, bytes)) = db.inspect_android_font(&format!("font-{i}"), sfnt) else {
            skipped += 1;
            continue;
        };
        let keys: Vec<_> = faces.iter().map(|(a,b)| (a.to_ascii_lowercase(),b.to_ascii_lowercase())).collect();
        if keys.iter().all(|k| known.contains(k)) { duplicate += 1; continue; }
        known.extend(keys.iter().cloned());
        let title = faces.iter().take(2).map(|(a,b)| format!("{a} {b}")).collect::<Vec<_>>().join(" / ");
        let title: String = title.chars().filter(|c| !c.is_control()).take(120).collect();
        fs::write(dir.join(&file), bytes.as_slice()).map_err(|_| "缓存空间不足，请清理空间后重试")?;
        rows.push(serde_json::json!({"file":file, "name":label, "title":title, "keys":keys, "size":bytes.len()}));
    }
    Ok(serde_json::json!({"rows":rows, "duplicate":duplicate, "skipped":skipped,
        "pending":pending_count, "bytes":pending_size, "installed":db.user_fonts().len()}).to_string())
}

// Only published batches are visible here. A failed move is retried next launch.
pub(super) fn activate(fonts: &Path) {
    let Ok(batches) = fs::read_dir(fonts.with_file_name("pending-fonts")) else { return };
    if fs::create_dir_all(fonts).is_err() { return; }
    for batch in batches.flatten() {
        let dir = batch.path();
        let Ok(files) = fs::read_dir(&dir) else { continue };
        for entry in files.flatten() {
            let name = entry.file_name().to_string_lossy().into_owned();
            if !wordcraft_fonts::is_font_file_name(&name) { continue; }
            let dest = fonts.join(format!("{}-{name}", batch.file_name().to_string_lossy()));
            if !dest.exists() {
                if let Err(e) = fs::rename(entry.path(), dest) { log::warn!("font activation failed: {e}"); }
            }
        }
        if fs::read_dir(&dir).is_ok_and(|mut it| it.all(|e| e.is_ok_and(|f| f.file_name() == "index.json"))) {
            let _ = fs::remove_file(dir.join("index.json"));
            let _ = fs::remove_dir(dir);
        }
    }
}
