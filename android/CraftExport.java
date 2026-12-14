package ai.storyteller.wordcraft;

import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.*;
import android.print.*;
import android.provider.OpenableColumns;
import android.webkit.MimeTypeMap;
import android.widget.Toast;
import java.io.*;
import java.util.Locale;

/** Read-only, per-URI grants for exports. No other private files are reachable. */
public final class CraftExport extends ContentProvider {
    private static final String AUTH = "ai.storyteller.wordcraft.android.exports";
    private static File root(Context c) { return new File(c.getFilesDir(), "cache/outgoing"); }
    private static File checked(Context c, Uri u) throws FileNotFoundException {
        if (!AUTH.equals(u.getAuthority()) || u.getPathSegments().size()!=2) throw new FileNotFoundException();
        String id=u.getPathSegments().get(0), name=u.getLastPathSegment();
        if (!id.matches("[0-9]+") || name==null || name.contains("/") || name.contains("\\")) throw new FileNotFoundException();
        File f=new File(new File(root(c),id),name);
        try {
            if (f.isFile() && f.getCanonicalFile().getParentFile().equals(new File(root(c).getCanonicalFile(),id))) return f;
        } catch (IOException ignored) {}
        throw new FileNotFoundException();
    }
    @Override public boolean onCreate(){ return true; }
    @Override public String getType(Uri u) {
        String name=u.getLastPathSegment();
        if (name==null) return null;
        String ext=name.substring(name.lastIndexOf('.')+1).toLowerCase(Locale.ROOT);
        String type=MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        return type!=null ? type : ("md".equals(ext) ? "text/markdown" : "application/octet-stream");
    }
    @Override public ParcelFileDescriptor openFile(Uri u,String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(checked(getContext(),u),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri u,String[] columns,String where,String[] args,String order) {
        try {
            File f=checked(getContext(),u);
            if(columns==null) columns=new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE};
            MatrixCursor result=new MatrixCursor(columns);
            MatrixCursor.RowBuilder row=result.newRow();
            for(String col:columns) {
                if(OpenableColumns.DISPLAY_NAME.equals(col)) row.add(f.getName());
                else if(OpenableColumns.SIZE.equals(col)) row.add(f.length());
                else row.add(null);
            }
            return result;
        } catch(FileNotFoundException e){return null;}
    }
    @Override public int delete(Uri u,String s,String[] a){throw new UnsupportedOperationException();}
    @Override public int update(Uri u,ContentValues v,String s,String[] a){throw new UnsupportedOperationException();}
    @Override public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException();}

    static void deliver(WordCraftActivity a,String path,boolean print) {
        File f=new File(path);
        Uri u=new Uri.Builder().scheme("content").authority(AUTH)
            .appendPath(f.getParentFile().getName()).appendPath(f.getName()).build();
        a.runOnUiThread(()->{
            try {
                File file=checked(a,u);
                if(print){
                    PrintManager manager=(PrintManager)a.getSystemService(Context.PRINT_SERVICE);
                    if(manager==null || manager.print(file.getName(),new PdfJob(file),null)==null)
                        throw new IOException("Print service unavailable");
                } else {
                    Intent send=new Intent(Intent.ACTION_SEND).setType(a.getContentResolver().getType(u))
                        .putExtra(Intent.EXTRA_STREAM,u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    send.setClipData(ClipData.newRawUri(file.getName(),u));
                    a.startActivity(Intent.createChooser(send,"分享文档"));
                }
            } catch(Exception e) {
                android.util.Log.e("WordCraft","Export delivery failed",e);
                Toast.makeText(a,print?"无法启动系统打印，请检查打印服务":"无法分享导出的文件",Toast.LENGTH_LONG).show();
            }
        });
    }
    private static final class PdfJob extends PrintDocumentAdapter {
        final File file;
        PdfJob(File file){this.file=file;}
        @Override public void onLayout(PrintAttributes old,PrintAttributes attrs,CancellationSignal cancel,
                                        LayoutResultCallback cb,Bundle extras){
            if(cancel.isCanceled()){cb.onLayoutCancelled();return;}
            cb.onLayoutFinished(new PrintDocumentInfo.Builder(file.getName())
                .setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
                .setPageCount(PrintDocumentInfo.PAGE_COUNT_UNKNOWN).build(),false);
        }
        @Override public void onWrite(PageRange[] ranges,ParcelFileDescriptor dest,CancellationSignal cancel,WriteResultCallback cb){
            // WordCraft has already applied the document's page range and print settings.
            new Thread(()->{
                try(OutputStream out=new ParcelFileDescriptor.AutoCloseOutputStream(dest);
                    InputStream in=new FileInputStream(file)){
                    byte[] buf=new byte[65536];
                    int n;
                    while(!cancel.isCanceled() && (n=in.read(buf))!=-1) out.write(buf,0,n);
                }catch(IOException e){
                    if(cancel.isCanceled()) cb.onWriteCancelled(); else cb.onWriteFailed("打印文件读取失败");
                    return;
                }
                if(cancel.isCanceled()) cb.onWriteCancelled();
                else cb.onWriteFinished(new PageRange[]{PageRange.ALL_PAGES});
            },"WordCraft-print").start();
        }
    }
}
