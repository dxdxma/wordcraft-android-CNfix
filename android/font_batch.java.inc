    private static final int FONT_PICK = 4713;
    private volatile String batchStatus = "";
    private volatile String batchSource = "";
    private volatile File batchCache;

    public String fontStatus() { return batchStatus; }
    public void fontProgress(String message) { batchStatus = "P" + message; }
    public String pollFontBundle() {
        String path = batchSource;
        batchSource = "";
        return path;
    }

    public void pickFontBundle() {
        runOnUiThread(() -> {
            if (batchCache != null) return;
            try {
                startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), FONT_PICK);
            } catch (Exception e) { finishFontScan("无法打开文件选择器"); }
        });
    }

    private static void discardScan(File dir) {
        if (dir == null) return;
        File[] files = dir.listFiles();
        if (files != null) for (File f : files) f.delete();
        dir.delete();
    }

    public void finishFontScan(String message) {
        File old = batchCache;
        batchCache = null;
        batchStatus = message.isEmpty() ? "" : "B" + message;
        if (old != null) new Thread(() -> discardScan(old), "FontCleanup").start();
    }

    private void readFontBundle(Uri uri) {
        fontProgress("正在读取文件…");
        new Thread(() -> {
            try {
                String name = displayName(uri, "").toLowerCase(java.util.Locale.ROOT);
                for (String ext : new String[]{".ttf", ".otf", ".ttc", ".otc", ".woff", ".woff2"}) {
                    if (name.endsWith(ext)) {
                        runOnUiThread(() -> {
                            batchStatus = "";
                            new android.app.AlertDialog.Builder(this).setTitle("导入字体？")
                                .setMessage(name + "\n单个字体导入后立即生效。")
                                .setNegativeButton("取消", null)
                                .setPositiveButton("导入", (d,w) -> stageFont(uri, ext)).show();
                        });
                        return;
                    }
                }
                if (!name.endsWith(".zip")) { finishFontScan("请选择字体文件或 ZIP 字体包"); return; }
                File dir = new File(getCacheDir(), "font-scan-" + java.util.UUID.randomUUID());
                if (!dir.mkdir()) throw new java.io.IOException();
                batchCache = dir;
                File source = new File(dir, "source.zip");
                try (InputStream in = getContentResolver().openInputStream(uri);
                     FileOutputStream out = new FileOutputStream(source)) {
                    if (in == null) throw new java.io.IOException();
                    byte[] buffer = new byte[65536];
                    long size = 0;
                    for (int n; (n = in.read(buffer)) != -1;) {
                        size += n;
                        if (size > (512L << 20)) throw new java.io.IOException();
                        out.write(buffer, 0, n);
                        fontProgress("已读取 " + (size >> 20) + " MiB");
                    }
                }
                fontProgress("正在扫描目录…");
                batchSource = source.getAbsolutePath();
            } catch (Exception e) { finishFontScan("读取失败，请检查文件权限、剩余空间和 ZIP 大小（最多 512 MiB）"); }
        }, "FontCopy").start();
    }

    public void fontChoices(String json) {
        try {
            org.json.JSONObject report = new org.json.JSONObject(json);
            org.json.JSONArray rows = report.getJSONArray("rows");
            int total = rows.length();
            String skipped = "重复 " + report.getInt("duplicate") + " 个，无法导入 " + report.getInt("skipped") + " 个";
            if (total == 0) { finishFontScan("没有可添加的字体。" + skipped); return; }
            boolean[] selected = new boolean[total];
            java.util.Arrays.fill(selected, true);
            String[] labels = new String[total];
            long[] sizes = new long[total];
            for (int i = 0; i < total; i++) {
                org.json.JSONObject row = rows.getJSONObject(i);
                sizes[i] = row.getLong("size");
                labels[i] = row.getString("title") + "\n" + row.getString("name") + " · " +
                    android.text.format.Formatter.formatFileSize(this, sizes[i]);
            }
            fontProgress("扫描完成，共 " + total + " 个可选文件");
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) { finishFontScan(""); return; }
                android.app.AlertDialog dialog = new android.app.AlertDialog.Builder(this)
                    .setMultiChoiceItems(labels, selected, (d,i,on) -> selected[i] = on)
                    .setNegativeButton("取消", (d,w) -> finishFontScan(""))
                    .setOnCancelListener(d -> finishFontScan(""))
                    .setPositiveButton("导入", null).create();
                dialog.setTitle("选择字体文件 · " + total + " 个\n" + skipped);
                dialog.show();
                android.widget.Button ok = dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE);
                Runnable update = () -> {
                    int n = 0;
                    for (boolean on : selected) if (on) n++;
                    ok.setEnabled(n > 0);
                    ok.setText("导入 (" + n + "/" + total + ")");
                };
                update.run();
                android.widget.ListView list = dialog.getListView();
                list.setOnItemClickListener((parent,view,i,id) -> {
                    selected[i] = list.isItemChecked(i);
                    update.run();
                });
                ok.setOnClickListener(view -> {
                    int count = 0;
                    long bytes = 0;
                    for (int i = 0; i < total; i++) if (selected[i]) { count++; bytes += sizes[i]; }
                    int pending = report.optInt("pending");
                    long combined = bytes + report.optLong("bytes");
                    if (count + pending + report.optInt("installed") > 1000 || combined > (512L << 20)) {
                        fontNotice("请减少勾选。用户字体最多 1000 个文件，待加载字体最多 512 MiB。");
                        return;
                    }
                    Runnable save = () -> {
                        dialog.dismiss();
                        fontProgress("正在保存所选字体…");
                        new Thread(() -> saveFontSelection(rows, selected), "FontSave").start();
                    };
                    if (count + pending > 20 || combined > (64L << 20)) {
                        new android.app.AlertDialog.Builder(this).setTitle("确认批量导入？")
                            .setMessage("本次选择 " + count + " 个字体文件，含此前等待生效的字体共 " +
                                (count + pending) + " 个（" + android.text.format.Formatter.formatFileSize(this, combined) +
                                "）。可能增加启动时间和内存占用，是否继续？")
                            .setNegativeButton("取消", null)
                            .setPositiveButton("继续导入", (d,w) -> save.run()).show();
                    } else save.run();
                });
            });
        } catch (Exception e) { finishFontScan("无法读取扫描结果"); }
    }

    private void saveFontSelection(org.json.JSONArray rows, boolean[] selected) {
        String id = java.util.UUID.randomUUID().toString();
        File tmp = new File(getFilesDir(), "font-stage-" + id);
        try {
            File pending = new File(getFilesDir(), "pending-fonts");
            if (!tmp.mkdir() || (!pending.isDirectory() && !pending.mkdir())) throw new java.io.IOException();
            org.json.JSONArray index = new org.json.JSONArray();
            for (int i = 0; i < selected.length; i++) if (selected[i]) {
                org.json.JSONObject row = rows.getJSONObject(i);
                String file = row.getString("file");
                if (!new File(batchCache, file).renameTo(new File(tmp, file))) throw new java.io.IOException();
                index.put(row);
            }
            try (FileOutputStream out = new FileOutputStream(new File(tmp, "index.json"))) {
                out.write(index.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
            }
            if (!tmp.renameTo(new File(pending, id))) throw new java.io.IOException();
            finishFontScan("已保存 " + index.length() + " 个字体文件，下次启动 WordCraft 时生效。");
        } catch (Exception e) {
            discardScan(tmp);
            finishFontScan("保存失败，请检查剩余空间后重试");
        }
    }
