package ai.storyteller.wordcraft;

import android.content.*;
import android.content.pm.PackageManager;
import android.database.*;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.Locale;

/** Same-signer clients query /fonts, then open /fonts/<encoded display name> for reading. */
public final class CraftFonts extends ContentProvider {
    public boolean onCreate() { return true; }

    private File directory() {
        if (getContext().getPackageManager().checkSignatures(android.os.Process.myUid(), Binder.getCallingUid())
                != PackageManager.SIGNATURE_MATCH) throw new SecurityException("Different signer");
        return new File(getContext().getFilesDir(), "fonts");
    }

    private boolean allowed(File dir, File file) {
        String name = file.getName().toLowerCase(Locale.ROOT);
        try {
            return !name.startsWith(".") && name.matches(".+\\.(ttf|otf|ttc|otc)")
                && file.isFile() && file.getCanonicalFile().equals(new File(dir.getCanonicalFile(), file.getName()));
        } catch (IOException e) { return false; }
    }

    public Cursor query(Uri uri, String[] columns, String selection, String[] args, String order) {
        File dir = directory();
        if (!"/fonts".equals(uri.getPath())) throw new IllegalArgumentException();
        if (columns == null) columns = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor cursor = new MatrixCursor(columns);
        File[] files = dir.listFiles();
        if (files != null) for (File file : files) if (allowed(dir, file)) {
            MatrixCursor.RowBuilder row = cursor.newRow();
            for (String column : columns) {
                if (OpenableColumns.DISPLAY_NAME.equals(column)) row.add(file.getName());
                else if (OpenableColumns.SIZE.equals(column)) row.add(file.length());
                else row.add(null);
            }
        }
        return cursor;
    }

    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File dir = directory();
        if (!"r".equals(mode) || uri.getPathSegments().size() != 2
                || !"fonts".equals(uri.getPathSegments().get(0))) throw new FileNotFoundException();
        String name = uri.getLastPathSegment();
        File file = new File(dir, name);
        if (!name.equals(file.getName()) || !allowed(dir, file)) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    public String getType(Uri uri) { return "application/octet-stream"; }
    public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
    public int update(Uri u, ContentValues v, String s, String[] a) { throw new UnsupportedOperationException(); }
    public int delete(Uri u, String s, String[] a) { throw new UnsupportedOperationException(); }
}
