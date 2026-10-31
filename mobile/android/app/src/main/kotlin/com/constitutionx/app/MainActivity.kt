package com.constitutionx.app

import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Hosts Flutter, plus one platform channel: saving the user's data export to Downloads, and
 * picking a PDF with the system document picker
 * (ADR 0016). It uses Android's Storage Access Framework, so the app needs no storage
 * permission and no third-party picker package. Only the chosen file is read, and only up to
 * [MAX_BYTES]; larger files are refused here before they reach Dart.
 */
class MainActivity : FlutterActivity() {
    private var pending: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL).setMethodCallHandler { call, result ->
            if (call.method == "saveDownload") {
                try {
                    val name = call.argument<String>("name")!!
                    val bytes = call.argument<ByteArray>("bytes")!!
                    val mime = call.argument<String>("mime") ?: "application/json"
                    result.success(saveDownload(name, bytes, mime))
                } catch (e: Exception) {
                    result.error("unsaved", "The file could not be saved.", null)
                }
                return@setMethodCallHandler
            }
            if (call.method != "pickPdf") {
                result.notImplemented()
                return@setMethodCallHandler
            }
            if (pending != null) {
                result.error("busy", "A picker is already open.", null)
                return@setMethodCallHandler
            }
            pending = result
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "application/pdf"
            }
            startActivityForResult(intent, REQUEST)
        }
    }

    @Deprecated("Activity result API kept for FlutterActivity compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQUEST) return
        val result = pending ?: return
        pending = null
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            result.success(null) // cancelled
            return
        }
        try {
            result.success(read(uri))
        } catch (e: TooLarge) {
            result.error("too_large", "The file is larger than the upload limit.", null)
        } catch (e: Exception) {
            result.error("unreadable", "The file could not be read.", null)
        }
    }

    /**
     * Saves the user's own data export to Downloads. Android 10+: the MediaStore Downloads
     * collection (no storage permission). Older: the app's own Downloads folder. Returns where
     * it went, for the message shown to the user.
     */
    private fun saveDownload(name: String, bytes: ByteArray, mime: String): String {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, mime)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("no download entry")
            contentResolver.openOutputStream(uri)!!.use { it.write(bytes) }
            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            contentResolver.update(uri, values, null, null)
            return "Download/$name"
        }
        val dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
        java.io.File(dir, name).writeBytes(bytes)
        return "app storage/Download/$name"
    }

    private class TooLarge : Exception()

    private fun read(uri: Uri): Map<String, Any> {
        var name = "document.pdf"
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) name = cursor.getString(0) ?: name
        }
        val bytes = contentResolver.openInputStream(uri)!!.use { input ->
            val buffer = java.io.ByteArrayOutputStream()
            val chunk = ByteArray(64 * 1024)
            while (true) {
                val read = input.read(chunk)
                if (read < 0) break
                if (buffer.size() + read > MAX_BYTES) throw TooLarge()
                buffer.write(chunk, 0, read)
            }
            buffer.toByteArray()
        }
        return mapOf("name" to name, "bytes" to bytes)
    }

    companion object {
        private const val CHANNEL = "constitutionx/documents"
        private const val REQUEST = 4101
        private const val MAX_BYTES = 10 * 1024 * 1024
    }
}
