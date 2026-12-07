package com.meshworker.app

import android.content.Context
import android.os.Build
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File
import kotlin.concurrent.thread

object TsnetBridge {
  const val LOCAL_PORT = 7869
  const val LOCAL_URL = "http://127.0.0.1:$LOCAL_PORT"
  const val TARGET = "100.99.35.110:7860"
  val AUTH_KEY: String get() = BuildConfig.TSNET_AUTH_KEY

  private val lock = Any()
  @Volatile private var process: Process? = null
  @Volatile private var lastStateDir: File? = null
  private val _isReady = MutableStateFlow(false)
  val isReady: StateFlow<Boolean> = _isReady

  fun setDynamicTargets(targets: List<String>) {
    val dir = lastStateDir ?: return
    val clean = targets.map { it.trim() }.filter { it.isNotEmpty() }.distinct()
    if (clean.isEmpty()) return
    try {
      File(dir, "target.txt").writeText(clean.joinToString(",") + "\n", Charsets.UTF_8)
    } catch (_: Exception) {}
  }

  fun ensureStarted(context: Context): Boolean {
    synchronized(lock) {
      val existing = process
      if (existing != null && existing.isAlive) return true
      _isReady.value = false

      val bin = File(context.applicationInfo.nativeLibraryDir, "libtsnet_bridge.so")
      if (!bin.exists() || AUTH_KEY.isBlank()) {
        if (!bin.exists()) RpcService.appendLog("[Tailscale P2P] Бинарник не найден: ${bin.absolutePath}")
        return false
      }

      val stateDir = File(context.filesDir, "tsnet").apply { mkdirs() }
      lastStateDir = stateDir
      val tmpDir = File(context.cacheDir, "tsnet_tmp").apply { mkdirs() }
      val rawModel = (Build.MODEL ?: "android").lowercase().replace(Regex("[^a-z0-9-]+"), "-").trim('-').take(24)
      val hostName = "murr-${rawModel.ifEmpty { "phone" }}"

      return try {
        val pb = ProcessBuilder(
          bin.absolutePath,
          "--listen", "127.0.0.1:$LOCAL_PORT",
          "--target", TARGET,
          "--authkey", AUTH_KEY,
          "--state", stateDir.absolutePath,
          "--hostname", hostName
        )
        pb.environment()["HOME"] = stateDir.absolutePath
        pb.environment()["TMPDIR"] = tmpDir.absolutePath
        pb.redirectErrorStream(true)
        val p = pb.start()
        process = p

        thread(isDaemon = true, name = "tsnet-watcher") {
          try {
            p.inputStream.bufferedReader().useLines { lines ->
              lines.forEach { raw ->
                val s = raw.trim()
                if (s.startsWith("TSNET_READY")) {
                  _isReady.value = true
                  RpcService.appendLog("[Tailscale P2P] Встроенный туннель готов ($TARGET)")
                } else if (s.contains("ERR")) {
                  RpcService.appendLog("[Tailscale P2P] $s")
                }
              }
            }
          } catch (_: Exception) {
          } finally {
            if (process === p) {
              _isReady.value = false
            }
          }
        }
        true
      } catch (e: Exception) {
        RpcService.appendLog("[Tailscale P2P] Ошибка запуска: ${e.message}")
        false
      }
    }
  }

  fun waitReady(timeoutMs: Long = 12000L): Boolean {
    val deadline = System.currentTimeMillis() + timeoutMs
    while (System.currentTimeMillis() < deadline) {
      if (_isReady.value) return true
      val p = process
      if (p != null && !p.isAlive) return false
      try {
        Thread.sleep(250)
      } catch (_: InterruptedException) {
        break
      }
    }
    return _isReady.value
  }

  fun stop() {
    synchronized(lock) {
      _isReady.value = false
      process?.let { if (it.isAlive) it.destroy() }
      process = null
    }
  }
}
