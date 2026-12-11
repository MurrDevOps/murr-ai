package com.meshworker.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Base64
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.EOFException
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.net.URI
import java.net.URL
import java.nio.ByteBuffer
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory
import kotlin.concurrent.thread

class RpcService : Service() {

  companion object {
    const val ACTION_START = "com.meshworker.app.START"
    const val ACTION_STOP = "com.meshworker.app.STOP"
    const val EXTRA_SERVER_URL = "server_url"
    const val EXTRA_RPC_PORT = "rpc_port"
    const val EXTRA_RAM_MB = "ram_mb"
    const val EXTRA_THREADS = "threads"
    const val MURR_BEACON_TOPIC = "murr_ai_beacon_9f4c2e71b8d3a605"
    private val TRY_CF_REGEX = Regex("https://[a-z0-9-]+\\.trycloudflare\\.com")

    private const val CHANNEL_ID = "mesh_worker_channel"
    private const val NOTIF_ID = 1001

    private val _isRunning = MutableStateFlow(false)
    val isRunning: StateFlow<Boolean> = _isRunning

    private val _tunnelStatus = MutableStateFlow("Выключен")
    val tunnelStatus: StateFlow<String> = _tunnelStatus

    private val _activeServerUrl = MutableStateFlow("")
    val activeServerUrl: StateFlow<String> = _activeServerUrl

    private val _logs = MutableStateFlow<List<String>>(emptyList())
    val logs: StateFlow<List<String>> = _logs

    fun appendLog(line: String) {
      _logs.value = (_logs.value + line).takeLast(120)
    }

    fun normalizeBaseUrl(raw: String): String {
      val trimmed = raw.trim().trimEnd('/')
      if (trimmed.isEmpty()) return "http://192.168.0.3:7860"
      if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) return trimmed
      if (trimmed.contains("trycloudflare.com") || (trimmed.contains(".") && !trimmed.contains(":") && !trimmed.first().isDigit() && !trimmed.startsWith("localhost"))) {
        return "https://$trimmed"
      }
      return if (trimmed.contains(":")) "http://$trimmed" else "http://$trimmed:7860"
    }

    private val CONTAINER_BRIDGE_REGEX = Regex("^http://172\\.(1[6-9]|2\\d|3[01])\\.")

    fun fetchBeaconUrls(): List<String> {
      val orderedUrls = mutableListOf<String>()
      val tsTargets = mutableListOf<String>()
      try {
        val conn = (URL("https://ntfy.sh/$MURR_BEACON_TOPIC/json?poll=1&since=all").openConnection() as HttpURLConnection).apply {
          requestMethod = "GET"
          connectTimeout = 4500
          readTimeout = 4500
          setRequestProperty("User-Agent", "murr-AI-Android/1.4")
        }
        val code = conn.responseCode
        val body = if (code in 200..299) conn.inputStream.bufferedReader(Charsets.UTF_8).readText() else ""
        conn.disconnect()
        if (code in 200..299) {
          val lines = body.lineSequence().map { it.trim() }.filter { it.isNotEmpty() }.toList()
          for (ln in lines.asReversed()) {
            try {
              val evt = JSONObject(ln)
              if (evt.optString("event") != "message") continue
              val msg = evt.optString("message", "")
              var entryCf = ""
              val entryDirect = mutableListOf<String>()
              try {
                val payload = JSONObject(msg)
                if (payload.optString("role") == "vault_only") continue
                val tst = payload.optString("tsnet_target", "").trim()
                if (tst.isNotEmpty() && !tsTargets.contains(tst)) tsTargets.add(tst)
                val pub = payload.optString("public_url", "").trim()
                if (pub.startsWith("http://") || pub.startsWith("https://")) entryCf = pub
                val arr = payload.optJSONArray("direct_urls")
                if (arr != null) {
                  for (i in 0 until arr.length()) {
                    val du = arr.optString(i, "").trim()
                    if (du.startsWith("http://") && !CONTAINER_BRIDGE_REGEX.containsMatchIn(du)) {
                      entryDirect.add(du)
                    }
                  }
                }
              } catch (_: Exception) {}
              if (entryCf.isEmpty()) {
                val m = TRY_CF_REGEX.find(msg)
                if (m != null) entryCf = m.value
              }
              if (entryCf.isNotEmpty() && !orderedUrls.contains(entryCf)) {
                orderedUrls.add(entryCf)
              }
              for (du in entryDirect) {
                if (!orderedUrls.contains(du)) orderedUrls.add(du)
              }
            } catch (_: Exception) {}
          }
        }
      } catch (_: Exception) {}
      if (tsTargets.isNotEmpty()) {
        TsnetBridge.setDynamicTargets(tsTargets.take(4))
      }
      return orderedUrls.take(8)
    }

    fun getLanBroadcastAddrs(): List<String> {
      val bcasts = mutableListOf<String>()
      try {
        val ifaces = NetworkInterface.getNetworkInterfaces()
        while (ifaces != null && ifaces.hasMoreElements()) {
          val ni = ifaces.nextElement()
          if (!ni.isUp || ni.isLoopback) continue
          for (ia in ni.interfaceAddresses) {
            val addr = ia.address
            val bcast = ia.broadcast
            if (addr is Inet4Address) {
              if (bcast != null) {
                val bs = bcast.hostAddress ?: ""
                if (bs.isNotEmpty() && !bcasts.contains(bs)) bcasts.add(bs)
              } else {
                val parts = (addr.hostAddress ?: "").split(".")
                if (parts.size == 4) {
                  val cand = "${parts[0]}.${parts[1]}.${parts[2]}.255"
                  if (!bcasts.contains(cand)) bcasts.add(cand)
                }
              }
            }
          }
        }
      } catch (_: Exception) {}
      if (!bcasts.contains("255.255.255.255")) bcasts.add("255.255.255.255")
      return bcasts
    }
  }

  private var process: Process? = null
  private var wakeLock: PowerManager.WakeLock? = null
  private val sessionSeq = AtomicInteger(0)
  @Volatile private var wsSocket: Socket? = null
  private val rng = SecureRandom()

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    when (intent?.action) {
      ACTION_STOP -> {
        stopAll()
        stopSelf()
        return START_NOT_STICKY
      }
      ACTION_START, null -> {
        val prefs = getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE)
        val rawServer = intent?.getStringExtra(EXTRA_SERVER_URL)
          ?: prefs.getString("server_addr", "192.168.0.3:7860")
          ?: "192.168.0.3:7860"
        val serverUrl = normalizeBaseUrl(rawServer)
        val rpcPort = intent?.getIntExtra(EXTRA_RPC_PORT, 50052) ?: 50052
        val ramMb = intent?.getIntExtra(EXTRA_RAM_MB, prefs.getInt("alloc_ram_mb", 2048)) ?: 2048
        val threads = intent?.getIntExtra(EXTRA_THREADS, prefs.getInt("alloc_threads", 4)) ?: 4
        stopAll()
        startForegroundNotif(ramMb, threads)
        startRpcAndTunnel(serverUrl, rpcPort, ramMb, threads)
      }
    }
    return START_STICKY
  }

  private fun startForegroundNotif(ramMb: Int, threads: Int) {
    val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      val ch = NotificationChannel(CHANNEL_ID, "murr AI Worker", NotificationManager.IMPORTANCE_LOW)
      nm.createNotificationChannel(ch)
    }

    val openIntent = PendingIntent.getActivity(
      this, 0, Intent(this, MainActivity::class.java),
      PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )
    val stopIntent = PendingIntent.getService(
      this, 1, Intent(this, RpcService::class.java).apply { action = ACTION_STOP },
      PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    val notif: Notification = NotificationCompat.Builder(this, CHANNEL_ID)
      .setContentTitle("murr AI · Воркер активен")
      .setContentText("ОЗУ: $ramMb МБ • Потоков: $threads")
      .setSmallIcon(android.R.drawable.stat_sys_upload_done)
      .setContentIntent(openIntent)
      .addAction(android.R.drawable.ic_media_pause, "Остановить", stopIntent)
      .setOngoing(true)
      .build()

    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
      startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
    } else {
      startForeground(NOTIF_ID, notif)
    }
  }

  private fun startRpcAndTunnel(serverUrl: String, rpcPort: Int, ramMb: Int, threads: Int) {
    val bin = File(applicationInfo.nativeLibraryDir, "librpc_server.so")
    if (!bin.exists()) {
      appendLog("[ERROR] Бинарник не найден: ${bin.absolutePath}")
      _isRunning.value = false
      _tunnelStatus.value = "Ошибка бинарника"
      stopSelf()
      return
    }

    val mySession = sessionSeq.incrementAndGet()
    TsnetBridge.ensureStarted(this)
    val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
    wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "MeshWorker::RpcLock").apply {
      acquire(12 * 60 * 60 * 1000L)
    }

    appendLog("[INFO] Запуск RPC на 127.0.0.1:$rpcPort (потоков: $threads, ОЗУ: $ramMb МБ)")
    thread(isDaemon = true) {
      try {
        val pb = ProcessBuilder(
          bin.absolutePath,
          "-H", "127.0.0.1",
          "-p", rpcPort.toString(),
          "-t", threads.toString()
        )
        pb.redirectErrorStream(true)
        val p = pb.start()
        process = p
        if (sessionSeq.get() == mySession) _isRunning.value = true
        p.inputStream.bufferedReader().useLines { lines ->
          lines.forEach { appendLog(it) }
        }
        val code = p.waitFor()
        appendLog("[INFO] RPC остановлен (код $code)")
      } catch (e: Exception) {
        appendLog("[ERROR] RPC: ${e.message}")
      } finally {
        if (sessionSeq.get() == mySession) _isRunning.value = false
      }
    }

    thread(isDaemon = true) {
      Thread.sleep(600)
      wsTunnelLoop(mySession, serverUrl, rpcPort, ramMb, threads)
    }
  }

  private fun sendWsFrame(out: OutputStream, writeLock: Any, opcode: Int, payload: ByteArray) {
    val mask = ByteArray(4)
    rng.nextBytes(mask)
    val len = payload.size
    val hdr = ByteArrayOutputStream(14)
    hdr.write(0x80 or (opcode and 0x0F))
    when {
      len < 126 -> hdr.write(0x80 or len)
      len < 65536 -> {
        hdr.write(0x80 or 126)
        hdr.write((len shr 8) and 0xFF)
        hdr.write(len and 0xFF)
      }
      else -> {
        hdr.write(0x80 or 127)
        val bb = ByteBuffer.allocate(8).putLong(len.toLong()).array()
        hdr.write(bb)
      }
    }
    hdr.write(mask)
    val masked = ByteArray(len)
    for (i in 0 until len) {
      masked[i] = (payload[i].toInt() xor mask[i and 3].toInt()).toByte()
    }
    synchronized(writeLock) {
      out.write(hdr.toByteArray())
      out.write(masked)
      out.flush()
    }
  }

  private fun readWsFrame(din: DataInputStream): Pair<Int, ByteArray> {
    var msgOpcode = -1
    val chunks = ByteArrayOutputStream()
    while (true) {
      val b1 = din.readUnsignedByte()
      val b2 = din.readUnsignedByte()
      val fin = (b1 and 0x80) != 0
      val opcode = b1 and 0x0F
      val masked = (b2 and 0x80) != 0
      var len = (b2 and 0x7F).toLong()
      if (len == 126L) {
        len = din.readUnsignedShort().toLong()
      } else if (len == 127L) {
        len = din.readLong()
      }
      val mask = if (masked) ByteArray(4).also { din.readFully(it) } else null
      val data = ByteArray(len.toInt())
      if (data.isNotEmpty()) din.readFully(data)
      if (mask != null) {
        for (i in data.indices) {
          data[i] = (data[i].toInt() xor mask[i and 3].toInt()).toByte()
        }
      }
      if (opcode == 0x8 || opcode == 0x9 || opcode == 0xA) {
        return opcode to data
      }
      if (msgOpcode < 0) msgOpcode = opcode
      if (data.isNotEmpty()) chunks.write(data)
      if (fin) return msgOpcode to chunks.toByteArray()
    }
  }

  private fun readHttpHeaders(inp: InputStream): String {
    val sb = StringBuilder()
    var matched = 0
    while (true) {
      val b = inp.read()
      if (b < 0) throw EOFException("EOF in HTTP headers")
      val c = b.toChar()
      sb.append(c)
      matched = when {
        c == '\r' && (matched == 0 || matched == 2) -> matched + 1
        c == '\n' && (matched == 1 || matched == 3) -> matched + 1
        else -> 0
      }
      if (matched == 4) break
    }
    return sb.toString()
  }

  private fun probeHost(candidateRaw: String): String? {
    val base = normalizeBaseUrl(candidateRaw)
    return try {
      val conn = (URL("$base/api/mesh").openConnection() as HttpURLConnection).apply {
        requestMethod = "GET"
        connectTimeout = 3500
        readTimeout = 3500
      }
      val code = conn.responseCode
      val body = if (code in 200..299) conn.inputStream.bufferedReader(Charsets.UTF_8).readText() else ""
      conn.disconnect()
      if (code in 200..299) {
        val obj = JSONObject(body)
        val pub = obj.optString("public_url", "").trim()
        // Sync peers list into backup_hosts automatically
        val peersArr = obj.optJSONArray("peers")
        if (peersArr != null && peersArr.length() > 0) {
          val prefs = getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE)
          val existing = (prefs.getString("backup_hosts", "") ?: "")
            .split(",").map { it.trim() }.filter { it.isNotEmpty() }.toMutableList()
          for (i in 0 until peersArr.length()) {
            val p = peersArr.optString(i, "").trim()
            if (p.isNotEmpty() && !existing.contains(p)) existing.add(p)
          }
          prefs.edit().putString("backup_hosts", existing.take(12).joinToString(", ")).apply()
        }
        if (base == TsnetBridge.LOCAL_URL) base else pub.ifBlank { base }
      } else null
    } catch (_: Exception) {
      null
    }
  }

  private fun resolveFallbackHost(excludeUrl: String): String? {
    val exclNorm = normalizeBaseUrl(excludeUrl)

    // 0. Встроенный Tailscale P2P туннель (работает на любом интернете без установки Tailscale)
    if (TsnetBridge.ensureStarted(this) && TsnetBridge.waitReady(8000L)) {
      if (TsnetBridge.LOCAL_URL != exclNorm) {
        val live = probeHost(TsnetBridge.LOCAL_URL)
        if (live != null) return live
      }
    }

    val prefs = getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE)
    val backups = (prefs.getString("backup_hosts", "") ?: "")
      .split(",").map { it.trim() }.filter { it.isNotEmpty() }

    for (cand in backups) {
      if (normalizeBaseUrl(cand) == exclNorm) continue
      val live = probeHost(cand)
      if (live != null) return live
    }

    // Global Cloud Beacon (works over LTE/4G/any Wi-Fi after downloading APK from GitHub)
    for (bu in fetchBeaconUrls()) {
      if (normalizeBaseUrl(bu) == exclNorm) continue
      val live = probeHost(bu)
      if (live != null) return live
    }

    // Multi-interface UDP LAN broadcast discovery (port 7864)
    try {
      DatagramSocket().use { sock ->
        sock.broadcast = true
        sock.soTimeout = 1500
        val req = "MESH_DISCOVER".toByteArray(Charsets.UTF_8)
        for (bcast in getLanBroadcastAddrs()) {
          try {
            val pkt = DatagramPacket(req, req.size, InetAddress.getByName(bcast), 7864)
            sock.send(pkt)
          } catch (_: Exception) {}
        }
        val buf = ByteArray(2048)
        val resp = DatagramPacket(buf, buf.size)
        sock.receive(resp)
        val obj = JSONObject(String(resp.data, 0, resp.length, Charsets.UTF_8))
        val pub = obj.optString("public_url", "").trim()
        val httpPort = obj.optInt("http_port", obj.optInt("port", 7860))
        val lanUrl = "http://${resp.address.hostAddress}:$httpPort"
        val chosen = pub.ifBlank { lanUrl }
        if (normalizeBaseUrl(chosen) != exclNorm) {
          val live = probeHost(chosen)
          if (live != null) return live
        }
      }
    } catch (_: Exception) {}

    return probeHost(excludeUrl)
  }

  private fun wsTunnelLoop(mySession: Int, initialServerUrl: String, rpcPort: Int, ramMb: Int, threads: Int) {
    var currentUrl = normalizeBaseUrl(initialServerUrl)
    _activeServerUrl.value = currentUrl

    while (sessionSeq.get() == mySession) {
      val streams = ConcurrentHashMap<Int, Socket>()
      val wsAlive = AtomicBoolean(true)
      val writeLock = Any()
      var localWs: Socket? = null

      try {
        val uri = URI(currentUrl)
        val isHttps = uri.scheme.equals("https", ignoreCase = true)
        val host = uri.host ?: throw Exception("Некорректный адрес: $currentUrl")
        val port = if (uri.port > 0) uri.port else if (isHttps) 443 else 80

        _tunnelStatus.value = "Подключение к $host..."
        val raw = Socket()
        raw.connect(InetSocketAddress(host, port), 6500)
        val sock: Socket = if (isHttps) {
          raw.soTimeout = 10000
          val ssl = (SSLSocketFactory.getDefault() as SSLSocketFactory)
            .createSocket(raw, host, port, true) as SSLSocket
          ssl.startHandshake()
          ssl
        } else {
          raw
        }
        sock.soTimeout = 75000
        localWs = sock
        wsSocket = sock

        val keyBytes = ByteArray(16).also { rng.nextBytes(it) }
        val wsKey = Base64.encodeToString(keyBytes, Base64.NO_WRAP)
        val hostHdr = if ((isHttps && port == 443) || (!isHttps && port == 80)) host else "$host:$port"
        val req = "GET /ws/worker HTTP/1.1\r\n" +
          "Host: $hostHdr\r\n" +
          "Upgrade: websocket\r\n" +
          "Connection: Upgrade\r\n" +
          "Sec-WebSocket-Key: $wsKey\r\n" +
          "Sec-WebSocket-Version: 13\r\n\r\n"
        val out = sock.getOutputStream()
        out.write(req.toByteArray(Charsets.US_ASCII))
        out.flush()

        val inp = sock.getInputStream()
        val respHeaders = readHttpHeaders(inp)
        if (!respHeaders.startsWith("HTTP/1.1 101")) {
          throw Exception("Upgrade failed: ${respHeaders.lineSequence().firstOrNull()}")
        }

        val reg = JSONObject().apply {
          put("type", "register")
          put("name", Build.MODEL ?: "Android")
          put("ram_mb", ramMb)
          put("mem_type", "ram")
          put("threads", threads)
        }
        sendWsFrame(out, writeLock, 0x1, reg.toString().toByteArray(Charsets.UTF_8))

        // Refresh peers list once connected
        thread(isDaemon = true) { probeHost(currentUrl) }

        // Heartbeat ping every 28s so Cloudflare 100s idle timeout never drops us
        thread(isDaemon = true) {
          while (wsAlive.get() && sessionSeq.get() == mySession) {
            try { Thread.sleep(28000) } catch (_: InterruptedException) { break }
            if (!wsAlive.get() || sessionSeq.get() != mySession) break
            try {
              sendWsFrame(out, writeLock, 0x9, "ping".toByteArray(Charsets.US_ASCII))
            } catch (_: Exception) {
              break
            }
          }
        }

        val din = DataInputStream(inp)
        while (sessionSeq.get() == mySession) {
          val (opcode, payload) = readWsFrame(din)
          if (opcode == 0x8) throw EOFException("Сервер закрыл WebSocket")
          if (opcode == 0x9) {
            sendWsFrame(out, writeLock, 0xA, payload)
            continue
          }
          if (opcode == 0xA) continue
          if (opcode == 0x1) {
            val msg = JSONObject(String(payload, Charsets.UTF_8))
            when (msg.optString("type")) {
              "registered" -> {
                val addr = msg.optString("addr", "")
                _tunnelStatus.value = "Туннель активен ($host)"
                appendLog("[WS] Подключено к хосту ($host) -> $addr")
              }
              "open" -> {
                val cid = msg.optInt("cid", 0)
                if (cid > 0) {
                  try {
                    val local = Socket()
                    local.tcpNoDelay = true
                    local.connect(InetSocketAddress("127.0.0.1", rpcPort), 3000)
                    streams[cid] = local
                    thread(isDaemon = true) {
                      try {
                        val buf = ByteArray(16384)
                        val lin = local.getInputStream()
                        while (sessionSeq.get() == mySession && wsAlive.get()) {
                          val n = lin.read(buf)
                          if (n <= 0) break
                          val frame = ByteArray(4 + n)
                          ByteBuffer.wrap(frame, 0, 4).putInt(cid)
                          System.arraycopy(buf, 0, frame, 4, n)
                          sendWsFrame(out, writeLock, 0x2, frame)
                        }
                      } catch (_: Exception) {
                      } finally {
                        streams.remove(cid)?.let { try { it.close() } catch (_: Exception) {} }
                        try {
                          val cl = JSONObject().apply { put("type", "close"); put("cid", cid) }
                          sendWsFrame(out, writeLock, 0x1, cl.toString().toByteArray(Charsets.UTF_8))
                        } catch (_: Exception) {}
                      }
                    }
                  } catch (e: Exception) {
                    appendLog("[WS] Не удалось открыть локальный RPC: ${e.message}")
                    try {
                      val cl = JSONObject().apply { put("type", "close"); put("cid", cid) }
                      sendWsFrame(out, writeLock, 0x1, cl.toString().toByteArray(Charsets.UTF_8))
                    } catch (_: Exception) {}
                  }
                }
              }
              "close" -> {
                val cid = msg.optInt("cid", 0)
                streams.remove(cid)?.let { try { it.close() } catch (_: Exception) {} }
              }
            }
          } else if (opcode == 0x2 && payload.size >= 4) {
            val cid = ByteBuffer.wrap(payload, 0, 4).int
            val local = streams[cid]
            if (local != null && payload.size > 4) {
              try {
                local.getOutputStream().write(payload, 4, payload.size - 4)
                local.getOutputStream().flush()
              } catch (_: Exception) {
                streams.remove(cid)?.let { try { it.close() } catch (_: Exception) {} }
              }
            }
          }
        }
      } catch (e: Exception) {
        if (sessionSeq.get() == mySession) {
          _tunnelStatus.value = "Поиск живого хоста..."
          appendLog("[WS] Разрыв ($currentUrl): ${e.message}")
          val alt = resolveFallbackHost(currentUrl)
          if (alt != null && normalizeBaseUrl(alt) != currentUrl) {
            currentUrl = normalizeBaseUrl(alt)
            _activeServerUrl.value = currentUrl
            getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE)
              .edit().putString("server_addr", currentUrl).apply()
            appendLog("[WS] Подвижный хост: переключился на $currentUrl")
          }
        }
      } finally {
        wsAlive.set(false)
        streams.values.forEach { try { it.close() } catch (_: Exception) {} }
        streams.clear()
        try { localWs?.close() } catch (_: Exception) {}
        if (wsSocket === localWs) wsSocket = null
      }
      if (sessionSeq.get() == mySession) {
        try { Thread.sleep(3500) } catch (_: InterruptedException) { break }
      }
    }
  }

  private fun stopAll() {
    sessionSeq.incrementAndGet()
    try { wsSocket?.close() } catch (_: Exception) {}
    wsSocket = null
    process?.let { if (it.isAlive) it.destroy() }
    process = null
    _isRunning.value = false
    _tunnelStatus.value = "Выключен"
    wakeLock?.let { if (it.isHeld) it.release() }
    wakeLock = null
  }

  override fun onDestroy() {
    stopAll()
    super.onDestroy()
  }
}
