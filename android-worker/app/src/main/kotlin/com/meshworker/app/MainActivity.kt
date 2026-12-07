package com.meshworker.app

import android.Manifest
import android.app.ActivityManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL
import kotlin.math.roundToInt

data class MurrPalette(
  val isDark: Boolean,
  val bg: Color,
  val elevated: Color,
  val surface: Color,
  val userBubble: Color,
  val userText: Color,
  val accent: Color,
  val accentSoft: Color,
  val accentText: Color,
  val border: Color,
  val text: Color,
  val muted: Color,
  val danger: Color,
)

private val MurrDark = MurrPalette(
  isDark = true,
  bg = Color(0xFF070908),
  elevated = Color(0xFF101514),
  surface = Color(0xFF171F1D),
  userBubble = Color(0xFF142824),
  userText = Color(0xFFE6F2EF),
  accent = Color(0xFF2F8476),
  accentSoft = Color(0xFF152925),
  accentText = Color(0xFF7CD4C4),
  border = Color(0x18FFFFFF),
  text = Color(0xFFEEF4F2),
  muted = Color(0xFF879893),
  danger = Color(0xFFE55B67),
)

private val MurrLight = MurrPalette(
  isDark = false,
  bg = Color(0xFFF6FAF9),
  elevated = Color(0xFFFFFFFF),
  surface = Color(0xFFE9F2F0),
  userBubble = Color(0xFFDFF0EC),
  userText = Color(0xFF152824),
  accent = Color(0xFF2C7A6E),
  accentSoft = Color(0xFFE2F1EE),
  accentText = Color(0xFF216359),
  border = Color(0xFFE0EBE8),
  text = Color(0xFF151F1D),
  muted = Color(0xFF677975),
  danger = Color(0xFFD94854),
)

class MainActivity : ComponentActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    TsnetBridge.ensureStarted(applicationContext)
    enableEdgeToEdge()
    setContent {
      MurrApp()
    }
  }
}

@Composable
fun MurrCatLogo(size: Dp, accent: Color, eyeColor: Color, modifier: Modifier = Modifier) {
  Canvas(modifier = modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val head = Path().apply {
      moveTo(w * 0.18f, h * 0.16f)
      lineTo(w * 0.36f, h * 0.31f)
      cubicTo(w * 0.45f, h * 0.28f, w * 0.55f, h * 0.28f, w * 0.64f, h * 0.31f)
      lineTo(w * 0.82f, h * 0.16f)
      lineTo(w * 0.80f, h * 0.43f)
      cubicTo(w * 0.87f, h * 0.54f, w * 0.86f, h * 0.88f, w * 0.50f, h * 0.88f)
      cubicTo(w * 0.14f, h * 0.88f, w * 0.13f, h * 0.54f, w * 0.20f, h * 0.43f)
      close()
    }
    drawPath(head, color = accent)

    // Left closed eye
    val leftEye = Path().apply {
      moveTo(w * 0.33f, h * 0.59f)
      quadraticTo(w * 0.38f, h * 0.65f, w * 0.43f, h * 0.59f)
    }
    drawPath(leftEye, color = eyeColor, style = Stroke(width = w * 0.045f, cap = StrokeCap.Round))

    // Right star eye
    val cx = w * 0.62f
    val cy = h * 0.58f
    val r = w * 0.085f
    val ri = r * 0.32f
    val star = Path().apply {
      moveTo(cx, cy - r)
      lineTo(cx + ri, cy - ri)
      lineTo(cx + r, cy)
      lineTo(cx + ri, cy + ri)
      lineTo(cx, cy + r)
      lineTo(cx - ri, cy + ri)
      lineTo(cx - r, cy)
      lineTo(cx - ri, cy - ri)
      close()
    }
    drawPath(star, color = eyeColor)
  }
}

private fun getRamInfoMb(context: Context): Pair<Int, Int> {
  val am = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
  val info = ActivityManager.MemoryInfo()
  am.getMemoryInfo(info)
  val avail = (info.availMem / (1024 * 1024)).toInt().coerceAtLeast(512)
  val total = (info.totalMem / (1024 * 1024)).toInt().coerceAtLeast(1024)
  return avail to total
}

private data class PoolStats(
  val vramMb: Int,
  val ramMb: Int,
  val totalMb: Int,
  val nodesOnline: Int,
)

private fun formatMemGb(mb: Int): String {
  return if (mb >= 1024) String.format("%.1f ГБ", mb / 1024.0) else "$mb МБ"
}

private data class CheckResult(
  val ok: Boolean,
  val message: String,
  val publicUrl: String = "",
  val pool: PoolStats? = null,
  val peers: List<String> = emptyList(),
)

private suspend fun checkServerConnection(rawAddr: String): CheckResult = withContext(Dispatchers.IO) {
  val baseUrl = RpcService.normalizeBaseUrl(rawAddr)
  val t0 = System.currentTimeMillis()
  try {
    val conn = (URL("$baseUrl/api/mesh").openConnection() as HttpURLConnection).apply {
      requestMethod = "GET"
      connectTimeout = 4000
      readTimeout = 4000
    }
    val code = conn.responseCode
    val body = (if (code in 200..299) conn.inputStream else conn.errorStream)
      ?.bufferedReader(Charsets.UTF_8)?.readText() ?: ""
    conn.disconnect()
    val ms = System.currentTimeMillis() - t0
    if (code in 200..299) {
      val obj = JSONObject(body)
      val model = obj.optString("active_model", "OK")
      val workers = obj.optJSONArray("workers")?.length() ?: 0
      val pub = obj.optString("public_url", "")
      val poolObj = obj.optJSONObject("pool")
      val pool = if (poolObj != null) {
        PoolStats(
          vramMb = poolObj.optInt("vram_mb", 0),
          ramMb = poolObj.optInt("ram_mb", 0),
          totalMb = poolObj.optInt("total_mb", 0),
          nodesOnline = poolObj.optInt("nodes_online", 1),
        )
      } else null
      val peersList = mutableListOf<String>()
      val peersArr = obj.optJSONArray("peers")
      if (peersArr != null) {
        for (i in 0 until peersArr.length()) {
          val u = peersArr.optString(i, "").trim()
          if (u.isNotEmpty()) peersList.add(u)
        }
      }
      CheckResult(true, "Подключено ($ms мс) · $model · воркеров: $workers", pub, pool, peersList)
    } else {
      CheckResult(false, "HTTP $code")
    }
  } catch (e: Exception) {
    CheckResult(false, "Нет связи: ${e.message ?: "таймаут"}")
  }
}

private suspend fun discoverTunnelUrl(currentAddr: String, context: Context? = null): CheckResult = withContext(Dispatchers.IO) {
  // 0. Встроенный Tailscale P2P (работает на любом интернете без установки Tailscale)
  if (context != null) {
    TsnetBridge.ensureStarted(context.applicationContext)
  }
  if (TsnetBridge.waitReady(9500L)) {
    val chk = checkServerConnection(TsnetBridge.LOCAL_URL)
    if (chk.ok) {
      return@withContext CheckResult(true, "Встроенный Tailscale P2P активен", TsnetBridge.LOCAL_URL, chk.pool, chk.peers)
    }
  }

  // 1. Глобальный облачный маяк (работает через 4G/LTE/любой интернет после скачивания с GitHub)
  for (bu in RpcService.fetchBeaconUrls()) {
    val chk = checkServerConnection(bu)
    if (chk.ok) {
      val chosen = chk.publicUrl.ifBlank { bu }
      return@withContext CheckResult(true, "Найден активный туннель через облачный маяк", chosen, chk.pool, chk.peers)
    }
  }

  // 2. UDP-поиск по всем подсетям Wi-Fi / LAN
  try {
    DatagramSocket().use { sock ->
      sock.broadcast = true
      sock.soTimeout = 1600
      val req = "MESH_DISCOVER".toByteArray(Charsets.UTF_8)
      for (bcast in RpcService.getLanBroadcastAddrs()) {
        try {
          val pkt = DatagramPacket(req, req.size, InetAddress.getByName(bcast), 7864)
          sock.send(pkt)
        } catch (_: Exception) {}
      }
      val buf = ByteArray(2048)
      val respPkt = DatagramPacket(buf, buf.size)
      sock.receive(respPkt)
      val obj = JSONObject(String(respPkt.data, 0, respPkt.length, Charsets.UTF_8))
      val pub = obj.optString("public_url", "")
      val httpPort = obj.optInt("http_port", obj.optInt("port", 7860))
      val lanUrl = "http://${respPkt.address.hostAddress}:$httpPort"
      val chosen = pub.ifBlank { lanUrl }
      val chk = checkServerConnection(chosen)
      if (chk.ok) {
        val label = if (pub.isNotBlank()) "Найден Cloudflare Tunnel в сети" else "Найден локальный ПК ($lanUrl)"
        return@withContext CheckResult(true, label, chk.publicUrl.ifBlank { chosen }, chk.pool, chk.peers)
      }
    }
  } catch (_: Exception) {}

  // 3. Проверка текущего адреса, если он уже живой
  if (currentAddr.isNotBlank()) {
    val res = checkServerConnection(currentAddr)
    if (res.ok) {
      val chosen = res.publicUrl.ifBlank { RpcService.normalizeBaseUrl(currentAddr) }
      return@withContext CheckResult(true, "Туннель активен", chosen, res.pool, res.peers)
    }
  }
  return@withContext CheckResult(false, "Активный хост сейчас не в сети")
}

private data class AuthResult(
  val ok: Boolean,
  val username: String = "",
  val token: String = "",
  val error: String = "",
  val serverUrl: String = "",
)

private suspend fun performAuth(
  currentAddr: String,
  context: Context,
  isRegister: Boolean,
  username: String,
  password: String,
): AuthResult = withContext(Dispatchers.IO) {
  val ep = if (isRegister) "/api/auth/register" else "/api/auth/login"
  val payload = JSONObject().apply {
    put("username", username.trim())
    put("password", password.trim())
  }.toString().toByteArray(Charsets.UTF_8)

  val candidates = mutableListOf<String>()
  val disc = discoverTunnelUrl(currentAddr, context)
  if (disc.ok && disc.publicUrl.isNotBlank()) candidates.add(disc.publicUrl)
  if (currentAddr.isNotBlank()) candidates.add(RpcService.normalizeBaseUrl(currentAddr))

  var lastErr = "Нет связи с сервером murr AI"
  for (base in candidates.distinct()) {
    try {
      val conn = (URL("$base$ep").openConnection() as HttpURLConnection).apply {
        requestMethod = "POST"
        doOutput = true
        connectTimeout = 6000
        readTimeout = 6000
        setRequestProperty("Content-Type", "application/json; charset=utf-8")
      }
      conn.outputStream.use { it.write(payload) }
      val code = conn.responseCode
      val body = (if (code in 200..299) conn.inputStream else conn.errorStream)
        ?.bufferedReader(Charsets.UTF_8)?.readText() ?: ""
      conn.disconnect()
      val obj = try { JSONObject(body) } catch (_: Exception) { JSONObject() }
      if (code in 200..299 && obj.optBoolean("ok", false)) {
        return@withContext AuthResult(
          ok = true,
          username = obj.optString("username", username.trim()),
          token = obj.optString("token", ""),
          serverUrl = base
        )
      }
      return@withContext AuthResult(ok = false, error = obj.optString("error", "Ошибка HTTP $code"))
    } catch (e: Exception) {
      lastErr = e.message ?: "таймаут"
    }
  }
  AuthResult(ok = false, error = "Нет связи с сервером: $lastErr")
}

private suspend fun fetchChatsFromServer(serverAddr: String, authToken: String): List<ChatSession> = withContext(Dispatchers.IO) {
  if (authToken.isBlank()) return@withContext emptyList()
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val conn = (URL("$base/api/chats").openConnection() as HttpURLConnection).apply {
      requestMethod = "GET"
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("X-Murr-Auth", authToken)
    }
    val code = conn.responseCode
    val body = if (code in 200..299) conn.inputStream.bufferedReader(Charsets.UTF_8).readText() else ""
    conn.disconnect()
    if (code !in 200..299 || body.isBlank()) return@withContext emptyList()
    val arr = JSONObject(body).optJSONArray("chats") ?: return@withContext emptyList()
    val list = mutableListOf<ChatSession>()
    for (i in 0 until arr.length()) {
      val obj = arr.getJSONObject(i)
      val msgsArr = obj.optJSONArray("messages") ?: JSONArray()
      val msgs = mutableListOf<ChatMsg>()
      for (j in 0 until msgsArr.length()) {
        val m = msgsArr.getJSONObject(j)
        msgs.add(ChatMsg(m.optString("role", "user"), m.optString("content", ""), m.optString("meta", "")))
      }
      if (msgs.isNotEmpty()) {
        list.add(
          ChatSession(
            id = obj.optString("id", "c_$i"),
            title = obj.optString("title", "Чат"),
            updatedAt = obj.optLong("updatedAt", 0L),
            messages = msgs
          )
        )
      }
    }
    list
  } catch (_: Exception) {
    emptyList()
  }
}

private suspend fun pushChatToServer(serverAddr: String, authToken: String, username: String, session: ChatSession) = withContext(Dispatchers.IO) {
  if (authToken.isBlank()) return@withContext
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val msgsArr = JSONArray()
    session.messages.forEach { m ->
      msgsArr.put(JSONObject().apply {
        put("role", m.role)
        put("content", m.content)
        if (m.meta.isNotEmpty()) put("meta", m.meta)
      })
    }
    val chatObj = JSONObject().apply {
      put("id", session.id)
      put("title", session.title)
      put("updatedAt", session.updatedAt)
      put("owner", username)
      put("source", "android")
      put("messages", msgsArr)
    }
    val payload = JSONObject().apply { put("chat", chatObj) }.toString().toByteArray(Charsets.UTF_8)
    val conn = (URL("$base/api/chats").openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      doOutput = true
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("Content-Type", "application/json; charset=utf-8")
      setRequestProperty("X-Murr-Auth", authToken)
    }
    conn.outputStream.use { it.write(payload) }
    conn.responseCode
    conn.disconnect()
  } catch (_: Exception) {}
}

private suspend fun deleteChatOnServer(serverAddr: String, authToken: String, chatId: String) = withContext(Dispatchers.IO) {
  if (authToken.isBlank()) return@withContext
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val payload = JSONObject().apply { put("id", chatId) }.toString().toByteArray(Charsets.UTF_8)
    val conn = (URL("$base/api/chats/delete").openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      doOutput = true
      connectTimeout = 4000
      readTimeout = 4000
      setRequestProperty("Content-Type", "application/json; charset=utf-8")
      setRequestProperty("X-Murr-Auth", authToken)
    }
    conn.outputStream.use { it.write(payload) }
    conn.responseCode
    conn.disconnect()
  } catch (_: Exception) {}
}

private suspend fun sendFeedbackToServer(
  serverAddr: String,
  authToken: String,
  username: String,
  category: String,
  contact: String,
  message: String,
): Pair<Boolean, String> = withContext(Dispatchers.IO) {
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val payload = JSONObject().apply {
      put("category", category)
      put("contact", contact)
      put("message", message)
      put("username", username)
      put("source", "android")
    }.toString().toByteArray(Charsets.UTF_8)
    val conn = (URL("$base/api/feedback").openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      doOutput = true
      connectTimeout = 5000
      readTimeout = 5000
      setRequestProperty("Content-Type", "application/json; charset=utf-8")
      if (authToken.isNotBlank()) setRequestProperty("X-Murr-Auth", authToken)
    }
    conn.outputStream.use { it.write(payload) }
    val code = conn.responseCode
    conn.disconnect()
    if (code in 200..299) true to "Спасибо! Отзыв отправлен."
    else false to "Ошибка сервера (HTTP $code)"
  } catch (e: Exception) {
    false to "Нет связи с сервером: ${e.message ?: "таймаут"}"
  }
}

@Composable
fun MurrApp() {
  val context = LocalContext.current
  val prefs = remember { context.getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE) }
  val (availMb, totalMb) = remember { getRamInfoMb(context) }
  val maxCores = remember { Runtime.getRuntime().availableProcessors().coerceAtLeast(1) }
  val maxAllocMb = remember(availMb) { ((availMb * 0.85f).toInt()).coerceAtLeast(512) }

  var isDark by remember { mutableStateOf(prefs.getBoolean("is_dark_theme", true)) }
  var serverAddr by remember { mutableStateOf(prefs.getString("server_addr", "192.168.0.3:7860") ?: "192.168.0.3:7860") }
  var becomeWorker by remember { mutableStateOf(true) }
  var allocRamMb by remember {
    mutableStateOf(prefs.getInt("alloc_ram_mb", (availMb / 2).coerceIn(512, maxAllocMb)).coerceIn(256, maxAllocMb))
  }
  var allocThreads by remember {
    mutableStateOf(prefs.getInt("alloc_threads", (maxCores / 2).coerceAtLeast(1)).coerceIn(1, maxCores))
  }
  var authToken by remember { mutableStateOf(prefs.getString("auth_token", "") ?: "") }
  var authUsername by remember { mutableStateOf(prefs.getString("auth_username", "") ?: "") }
  var screen by remember { mutableStateOf(if (authToken.isBlank()) "auth" else "setup") }

  val palette = if (isDark) MurrDark else MurrLight

  val setDarkTheme: (Boolean) -> Unit = { dark ->
    isDark = dark
    prefs.edit().putBoolean("is_dark_theme", dark).apply()
  }

  val startWorkerService = {
    prefs.edit()
      .putString("server_addr", serverAddr)
      .putBoolean("become_worker", becomeWorker)
      .putInt("alloc_ram_mb", allocRamMb)
      .putInt("alloc_threads", allocThreads)
      .apply()

    if (becomeWorker) {
      val intent = Intent(context, RpcService::class.java).apply {
        action = RpcService.ACTION_START
        putExtra(RpcService.EXTRA_SERVER_URL, serverAddr)
        putExtra(RpcService.EXTRA_RPC_PORT, 50052)
        putExtra(RpcService.EXTRA_RAM_MB, allocRamMb)
        putExtra(RpcService.EXTRA_THREADS, allocThreads)
      }
      ContextCompat.startForegroundService(context, intent)
    } else {
      val stop = Intent(context, RpcService::class.java).apply { action = RpcService.ACTION_STOP }
      context.startService(stop)
    }
  }

  val notifLauncher = rememberLauncherForActivityResult(
    ActivityResultContracts.RequestPermission()
  ) { _ ->
    startWorkerService()
    screen = "chat"
  }

  MaterialTheme(
    colorScheme = if (isDark) darkColorScheme(
      background = palette.bg,
      surface = palette.elevated,
      primary = palette.accent,
      onBackground = palette.text,
      onSurface = palette.text,
    ) else lightColorScheme(
      background = palette.bg,
      surface = palette.elevated,
      primary = palette.accent,
      onBackground = palette.text,
      onSurface = palette.text,
    )
  ) {
    Surface(modifier = Modifier.fillMaxSize(), color = palette.bg) {
      if (screen == "auth") {
        AuthScreen(
          p = palette,
          serverAddr = serverAddr,
          onToggleTheme = { setDarkTheme(!isDark) },
          onAuthSuccess = { user, tok, liveUrl ->
            authUsername = user
            authToken = tok
            if (liveUrl.isNotBlank()) serverAddr = liveUrl
            prefs.edit()
              .putString("auth_username", user)
              .putString("auth_token", tok)
              .putString("server_addr", serverAddr)
              .apply()
            screen = "setup"
          }
        )
      } else if (screen == "setup") {
        SetupScreen(
          p = palette,
          serverAddr = serverAddr,
          onServerAddrChange = { serverAddr = it },
          becomeWorker = becomeWorker,
          onBecomeWorkerChange = { becomeWorker = it },
          allocRamMb = allocRamMb,
          maxAllocMb = maxAllocMb,
          availMb = availMb,
          totalMb = totalMb,
          onRamChange = { allocRamMb = it },
          allocThreads = allocThreads,
          maxCores = maxCores,
          onThreadsChange = { allocThreads = it },
          onToggleTheme = { setDarkTheme(!isDark) },
          onContinue = {
            if (becomeWorker && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
              ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) {
              notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
              startWorkerService()
              screen = "chat"
            }
          }
        )
      } else {
        ChatScreen(
          p = palette,
          onSetDarkTheme = setDarkTheme,
          authToken = authToken,
          authUsername = authUsername,
          onLogout = {
            authToken = ""
            authUsername = ""
            prefs.edit().remove("auth_token").remove("auth_username").apply()
            screen = "auth"
          },
          serverAddr = serverAddr,
          onServerAddrChange = { serverAddr = it },
          becomeWorker = becomeWorker,
          onBecomeWorkerChange = { becomeWorker = it },
          allocRamMb = allocRamMb,
          maxAllocMb = maxAllocMb,
          onRamChange = { allocRamMb = it },
          allocThreads = allocThreads,
          maxCores = maxCores,
          onThreadsChange = { allocThreads = it },
          onApplyWorker = { startWorkerService() }
        )
      }
    }
  }
}

@Composable
fun AuthScreen(
  p: MurrPalette,
  serverAddr: String,
  onToggleTheme: () -> Unit,
  onAuthSuccess: (String, String, String) -> Unit,
) {
  val context = LocalContext.current
  val scope = rememberCoroutineScope()
  var isRegister by remember { mutableStateOf(false) }
  var username by remember { mutableStateOf("") }
  var password by remember { mutableStateOf("") }
  var isLoading by remember { mutableStateOf(false) }
  var errorText by remember { mutableStateOf("") }

  Column(
    modifier = Modifier
      .fillMaxSize()
      .windowInsetsPadding(WindowInsets.systemBars)
      .verticalScroll(rememberScrollState())
      .padding(22.dp),
    verticalArrangement = Arrangement.spacedBy(16.dp)
  ) {
    Row(
      modifier = Modifier.fillMaxWidth(),
      horizontalArrangement = Arrangement.SpaceBetween,
      verticalAlignment = Alignment.CenterVertically
    ) {
      Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        MurrCatLogo(size = 42.dp, accent = p.accent, eyeColor = p.bg)
        Column {
          Text("murr AI", fontSize = 21.sp, fontWeight = FontWeight.Bold, color = p.text)
          Text("Шаг 1 из 2 · Аккаунт", fontSize = 12.sp, color = p.muted)
        }
      }
      OutlinedButton(
        onClick = onToggleTheme,
        shape = RoundedCornerShape(999.dp),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
      ) {
        Text(if (p.isDark) "Светлая" else "Тёмная", fontSize = 12.sp, color = p.accentText)
      }
    }

    Spacer(modifier = Modifier.height(6.dp))
    Text(
      if (isRegister) "Создайте аккаунт" else "Добро пожаловать",
      fontSize = 24.sp,
      fontWeight = FontWeight.Bold,
      color = p.text
    )
    Text(
      "История чатов и отзывы привязываются к вашему нику и синхронизируются между устройствами.",
      fontSize = 13.5.sp,
      color = p.muted
    )

    Row(
      modifier = Modifier
        .fillMaxWidth()
        .clip(RoundedCornerShape(14.dp))
        .background(p.surface)
        .padding(4.dp),
      horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
      Box(
        modifier = Modifier
          .weight(1f)
          .clip(RoundedCornerShape(10.dp))
          .background(if (!isRegister) p.accent else Color.Transparent)
          .clickable { isRegister = false; errorText = "" }
          .padding(vertical = 10.dp),
        contentAlignment = Alignment.Center
      ) {
        Text("Вход", fontWeight = FontWeight.SemiBold, color = if (!isRegister) Color.White else p.muted)
      }
      Box(
        modifier = Modifier
          .weight(1f)
          .clip(RoundedCornerShape(10.dp))
          .background(if (isRegister) p.accent else Color.Transparent)
          .clickable { isRegister = true; errorText = "" }
          .padding(vertical = 10.dp),
        contentAlignment = Alignment.Center
      ) {
        Text("Регистрация", fontWeight = FontWeight.SemiBold, color = if (isRegister) Color.White else p.muted)
      }
    }

    OutlinedTextField(
      value = username,
      onValueChange = { username = it; errorText = "" },
      label = { Text("Никнейм") },
      placeholder = { Text("Например, egor") },
      singleLine = true,
      shape = RoundedCornerShape(14.dp),
      modifier = Modifier.fillMaxWidth()
    )

    OutlinedTextField(
      value = password,
      onValueChange = { password = it; errorText = "" },
      label = { Text("Пароль") },
      placeholder = { Text("Минимум 4 символа") },
      singleLine = true,
      visualTransformation = PasswordVisualTransformation(),
      shape = RoundedCornerShape(14.dp),
      modifier = Modifier.fillMaxWidth()
    )

    if (errorText.isNotEmpty()) {
      Text(errorText, fontSize = 13.sp, color = p.danger)
    }

    Spacer(modifier = Modifier.weight(1f))

    Button(
      enabled = !isLoading,
      onClick = {
        val u = username.trim()
        val pw = password.trim()
        if (u.isEmpty() || pw.isEmpty()) {
          errorText = "Введите ник и пароль"
          return@Button
        }
        scope.launch {
          isLoading = true
          errorText = ""
          val res = performAuth(serverAddr, context, isRegister, u, pw)
          isLoading = false
          if (res.ok && res.token.isNotBlank()) {
            onAuthSuccess(res.username, res.token, res.serverUrl)
          } else {
            errorText = res.error.ifBlank { "Ошибка авторизации" }
          }
        }
      },
      colors = ButtonDefaults.buttonColors(containerColor = p.accent),
      shape = RoundedCornerShape(16.dp),
      modifier = Modifier
        .fillMaxWidth()
        .height(54.dp)
    ) {
      Text(
        text = if (isLoading) "Подключение к сети..." else if (isRegister) "Зарегистрироваться и далее" else "Войти и далее",
        fontSize = 15.sp,
        fontWeight = FontWeight.SemiBold,
        color = Color.White
      )
    }
  }
}

@Composable
fun SetupScreen(
  p: MurrPalette,
  serverAddr: String,
  onServerAddrChange: (String) -> Unit,
  becomeWorker: Boolean,
  onBecomeWorkerChange: (Boolean) -> Unit,
  allocRamMb: Int,
  maxAllocMb: Int,
  availMb: Int,
  totalMb: Int,
  onRamChange: (Int) -> Unit,
  allocThreads: Int,
  maxCores: Int,
  onThreadsChange: (Int) -> Unit,
  onToggleTheme: () -> Unit,
  onContinue: () -> Unit,
) {
  val scope = rememberCoroutineScope()
  val setupCtx = LocalContext.current
  var checkStatus by remember { mutableStateOf<Pair<Boolean, String>?>(null) }
  var isChecking by remember { mutableStateOf(false) }

  LaunchedEffect(Unit) {
    isChecking = true
    val found = discoverTunnelUrl(serverAddr, setupCtx)
    if (found.ok && found.publicUrl.isNotBlank()) {
      onServerAddrChange(found.publicUrl)
      checkStatus = true to "${found.message}: ${found.publicUrl}"
    }
    isChecking = false
  }

  Column(
    modifier = Modifier
      .fillMaxSize()
      .windowInsetsPadding(WindowInsets.systemBars)
      .verticalScroll(rememberScrollState())
      .padding(20.dp),
    verticalArrangement = Arrangement.spacedBy(14.dp)
  ) {
    Row(
      modifier = Modifier.fillMaxWidth(),
      horizontalArrangement = Arrangement.SpaceBetween,
      verticalAlignment = Alignment.CenterVertically
    ) {
      Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        MurrCatLogo(size = 40.dp, accent = p.accent, eyeColor = p.bg)
        Column {
          Text("murr AI", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = p.text)
          Text("Личный ИИ-помощник", fontSize = 12.sp, color = p.muted)
        }
      }
      OutlinedButton(
        onClick = onToggleTheme,
        shape = RoundedCornerShape(999.dp),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
      ) {
        Text(if (p.isDark) "Светлая" else "Тёмная", fontSize = 12.sp, color = p.accentText)
      }
    }

    Text("Сколько ресурсов выделим?", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = p.text)
    Text(
      "Настройте подключение к узлу и память телефона. После этого сразу откроется чат.",
      fontSize = 13.5.sp,
      color = p.muted
    )

    OutlinedTextField(
      value = serverAddr,
      onValueChange = { onServerAddrChange(it); checkStatus = null },
      label = { Text("Ссылка Cloudflare или IP:ПОРТ ПК") },
      placeholder = { Text("https://...trycloudflare.com или 192.168.0.3:7860") },
      singleLine = true,
      shape = RoundedCornerShape(14.dp),
      modifier = Modifier.fillMaxWidth()
    )

    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
      OutlinedButton(
        enabled = !isChecking,
        onClick = {
          scope.launch {
            isChecking = true
            val res = checkServerConnection(serverAddr)
            if (res.ok && res.publicUrl.isNotBlank() && !serverAddr.contains("trycloudflare.com") && RpcService.normalizeBaseUrl(serverAddr) != TsnetBridge.LOCAL_URL) {
              onServerAddrChange(res.publicUrl)
              checkStatus = true to "${res.message} · подтянут Cloudflare"
            } else {
              checkStatus = res.ok to res.message
            }
            isChecking = false
          }
        },
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.weight(1f)
      ) {
        Text(if (isChecking) "Проверка..." else "Проверить связь", fontSize = 12.5.sp)
      }
      OutlinedButton(
        enabled = !isChecking,
        onClick = {
          scope.launch {
            isChecking = true
            val res = discoverTunnelUrl(serverAddr)
            if (res.ok && res.publicUrl.isNotBlank()) onServerAddrChange(res.publicUrl)
            checkStatus = res.ok to res.message
            isChecking = false
          }
        },
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.weight(1f)
      ) {
        Text("Найти туннель", fontSize = 12.5.sp)
      }
    }

    checkStatus?.let { (ok, msg) ->
      Text(
        text = (if (ok) "✓ " else "✕ ") + msg,
        fontSize = 12.5.sp,
        color = if (ok) p.accentText else p.danger
      )
    }

    Card(
      colors = CardDefaults.cardColors(containerColor = p.elevated),
      shape = RoundedCornerShape(16.dp),
      modifier = Modifier
        .fillMaxWidth()
        .border(1.dp, p.border, RoundedCornerShape(16.dp))
    ) {
      Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column {
          Text("Выделяемые ресурсы", fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = p.text)
          Text("Выберите, сколько ОЗУ и потоков CPU отдавать в сеть", fontSize = 12.sp, color = p.muted)
        }

        HorizontalDivider(color = p.border)
        Column {
          Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("Выделить ОЗУ", fontSize = 13.sp, color = p.muted)
            Text("$allocRamMb МБ", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
          }
          Slider(
            value = allocRamMb.toFloat(),
            onValueChange = { onRamChange((it / 128f).roundToInt() * 128) },
            valueRange = 256f..maxAllocMb.toFloat().coerceAtLeast(512f)
          )
          Text("Свободно: $availMb из $totalMb МБ · макс. 85%: $maxAllocMb МБ", fontSize = 11.5.sp, color = p.muted)
        }

        Column {
          Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("Потоков CPU", fontSize = 13.sp, color = p.muted)
            Text("$allocThreads из $maxCores", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
          }
          Slider(
            value = allocThreads.toFloat(),
            onValueChange = { onThreadsChange(it.roundToInt().coerceIn(1, maxCores)) },
            valueRange = 1f..maxCores.toFloat().coerceAtLeast(1f)
          )
        }
      }
    }

    Spacer(modifier = Modifier.weight(1f))

    Button(
      onClick = onContinue,
      colors = ButtonDefaults.buttonColors(containerColor = p.accent),
      shape = RoundedCornerShape(16.dp),
      modifier = Modifier
        .fillMaxWidth()
        .height(54.dp)
    ) {
      Text(
        text = if (becomeWorker) "Выделить ресурсы и открыть чат" else "Открыть чат",
        fontSize = 15.sp,
        fontWeight = FontWeight.SemiBold,
        color = Color.White
      )
    }
  }
}

@Composable
fun ChatScreen(
  p: MurrPalette,
  onSetDarkTheme: (Boolean) -> Unit,
  authToken: String,
  authUsername: String,
  onLogout: () -> Unit,
  serverAddr: String,
  onServerAddrChange: (String) -> Unit,
  becomeWorker: Boolean,
  onBecomeWorkerChange: (Boolean) -> Unit,
  allocRamMb: Int,
  maxAllocMb: Int,
  onRamChange: (Int) -> Unit,
  allocThreads: Int,
  maxCores: Int,
  onThreadsChange: (Int) -> Unit,
  onApplyWorker: () -> Unit,
) {
  val context = LocalContext.current
  val scope = rememberCoroutineScope()
  val drawerState = rememberDrawerState(DrawerValue.Closed)
  val listState = rememberLazyListState()

  val isWorkerRunning by RpcService.isRunning.collectAsState()
  val tunnelStatus by RpcService.tunnelStatus.collectAsState()
  val activeServiceUrl by RpcService.activeServerUrl.collectAsState()
  val logs by RpcService.logs.collectAsState()

  var savedChats by remember(authUsername) { mutableStateOf(ChatStorage.load(context, authUsername)) }
  var currentChatId by remember { mutableStateOf<String?>(null) }
  var messages by remember { mutableStateOf<List<ChatMsg>>(emptyList()) }
  var inputText by remember { mutableStateOf("") }
  var isGenerating by remember { mutableStateOf(false) }
  var genJob by remember { mutableStateOf<Job?>(null) }

  val settingsAnim = remember { Animatable(0f) }
  val settingsProgress = settingsAnim.value
  val settingsSpring = remember { spring<Float>(dampingRatio = 0.86f, stiffness = Spring.StiffnessMediumLow) }
  var showLogs by remember { mutableStateOf(false) }
  var showFeedback by remember { mutableStateOf(false) }
  var fbCategory by remember { mutableStateOf("Идея") }
  var fbContact by remember { mutableStateOf("") }
  var fbMessage by remember { mutableStateOf("") }
  var fbStatus by remember { mutableStateOf<Pair<Boolean, String>?>(null) }
  var fbSending by remember { mutableStateOf(false) }
  var settingsCheckStatus by remember { mutableStateOf<Pair<Boolean, String>?>(null) }
  var settingsChecking by remember { mutableStateOf(false) }
  var poolStats by remember { mutableStateOf<PoolStats?>(null) }
  val prefs = remember { context.getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE) }
  var systemPrompt by remember { mutableStateOf(prefs.getString("system_prompt", "") ?: "") }
  var backupHosts by remember { mutableStateOf(prefs.getString("backup_hosts", "") ?: "") }
  var attachedFile by remember { mutableStateOf<Pair<String, String>?>(null) }
  var updateInfo by remember { mutableStateOf<Pair<String, String>?>(null) }

  val filePickerLauncher = rememberLauncherForActivityResult(
    contract = ActivityResultContracts.OpenDocument()
  ) { uri: Uri? ->
    if (uri != null) {
      try {
        var displayName = "file.txt"
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
          if (c.moveToFirst()) {
            val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (idx >= 0) displayName = c.getString(idx) ?: displayName
          }
        }
        val rawText = context.contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { r ->
          val buf = CharArray(40000)
          val n = r.read(buf)
          if (n > 0) String(buf, 0, n) else ""
        } ?: ""
        if (rawText.isNotBlank()) {
          attachedFile = displayName to rawText
        }
      } catch (_: Exception) {}
    }
  }

  // Check for APK updates
  LaunchedEffect(serverAddr) {
    if (serverAddr.isBlank()) return@LaunchedEffect
    withContext(Dispatchers.IO) {
      try {
        val baseUrl = RpcService.normalizeBaseUrl(serverAddr)
        val conn = (URL("$baseUrl/api/version").openConnection() as HttpURLConnection).apply {
          connectTimeout = 3500
          readTimeout = 3500
        }
        if (conn.responseCode in 200..299) {
          val raw = conn.inputStream.bufferedReader().readText()
          val obj = JSONObject(raw)
          val remoteCode = obj.optInt("android_version_code", 2)
          val remoteVer = obj.optString("android_version", "")
          val apkPath = obj.optString("apk_url", "/MeshWorker.apk")
          if (remoteCode > 2 && remoteVer.isNotBlank()) {
            withContext(Dispatchers.Main) {
              updateInfo = remoteVer to "$baseUrl$apkPath"
            }
          }
        }
        conn.disconnect()
      } catch (_: Exception) {}
    }
  }

  // Pull chats from PC backup if local storage is empty
  LaunchedEffect(serverAddr, authToken) {
    if (savedChats.isEmpty() && serverAddr.isNotBlank() && authToken.isNotBlank()) {
      val remote = fetchChatsFromServer(serverAddr, authToken)
      if (remote.isNotEmpty()) {
        savedChats = remote
        ChatStorage.save(context, remote, authUsername)
      }
    }
  }

  // Sync background tunnel failover URL into UI state automatically
  LaunchedEffect(activeServiceUrl) {
    if (activeServiceUrl.isNotBlank() && RpcService.normalizeBaseUrl(serverAddr) != activeServiceUrl) {
      onServerAddrChange(activeServiceUrl)
    }
  }

  LaunchedEffect(settingsProgress > 0.5f, serverAddr) {
    if (settingsProgress > 0.5f) {
      val res = checkServerConnection(serverAddr)
      if (res.pool != null) poolStats = res.pool
      if (res.peers.isNotEmpty()) {
        val merged = (backupHosts.split(",").map { it.trim() }.filter { it.isNotEmpty() } + res.peers)
          .distinct().take(12).joinToString(", ")
        if (merged != backupHosts) {
          backupHosts = merged
          prefs.edit().putString("backup_hosts", merged).apply()
        }
      }
    }
  }

  fun openSettings() {
    scope.launch { settingsAnim.animateTo(1f, settingsSpring) }
  }

  fun closeSettings() {
    scope.launch { settingsAnim.animateTo(0f, settingsSpring) }
  }

  BackHandler(enabled = settingsProgress > 0.5f) {
    closeSettings()
  }

  fun persistCurrent(msgs: List<ChatMsg>) {
    if (msgs.isEmpty()) return
    val title = (msgs.firstOrNull { it.role == "user" }?.content ?: "Чат").take(42)
    val id = currentChatId ?: ("c_" + System.currentTimeMillis()).also { currentChatId = it }
    val session = ChatSession(id, title, System.currentTimeMillis(), msgs)
    val updated = listOf(session) + savedChats.filterNot { it.id == id }
    savedChats = updated
    ChatStorage.save(context, updated, authUsername)
    scope.launch { pushChatToServer(serverAddr, authToken, authUsername, session) }
  }

  fun startNewChat() {
    genJob?.cancel()
    isGenerating = false
    currentChatId = null
    messages = emptyList()
  }

  fun sendMessage(text: String) {
    val filePair = attachedFile
    var trimmed = text.trim()
    if ((trimmed.isEmpty() && filePair == null) || isGenerating) return
    if (filePair != null) {
      val ext = filePair.first.substringAfterLast('.', "").lowercase().filter { it.isLetterOrDigit() }
      val block = "📎 Файл: `${filePair.first}`\n```$ext\n${filePair.second}\n```"
      trimmed = if (trimmed.isNotEmpty()) "$trimmed\n\n$block" else block
      attachedFile = null
    }
    inputText = ""

    val withUser = messages + ChatMsg("user", trimmed)
    messages = withUser + ChatMsg("assistant", "")
    isGenerating = true

    genJob = scope.launch {
      val t0 = System.nanoTime()
      var reply = ""
      var chunks = 0
      var finalMeta = ""

      try {
        withContext(Dispatchers.IO) {
          val candidateUrls = mutableListOf(serverAddr)
          backupHosts.split(",").map { it.trim() }.filter { it.isNotEmpty() }.forEach {
            if (!candidateUrls.contains(it)) candidateUrls.add(it)
          }

          var activeConn: HttpURLConnection? = null
          var lastErr: Exception? = null
          val reqMsgs = JSONArray()
          withUser.takeLast(12).forEach { m ->
            reqMsgs.put(JSONObject().apply {
              put("role", m.role)
              put("content", m.content)
            })
          }
          val payload = JSONObject().apply {
            put("messages", reqMsgs)
            if (systemPrompt.isNotBlank()) put("system_prompt", systemPrompt.trim())
            put("max_new_tokens", 1024)
            put("temperature", 0.8)
            put("top_p", 0.9)
          }
          val bodyBytes = payload.toString().toByteArray(Charsets.UTF_8)

          for (cand in candidateUrls) {
            try {
              val baseUrl = RpcService.normalizeBaseUrl(cand)
              val conn = (URL("$baseUrl/api/chat").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                doOutput = true
                connectTimeout = 6000
                readTimeout = 300000
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
              }
              conn.outputStream.use { it.write(bodyBytes) }
              if (conn.responseCode in 200..299) {
                activeConn = conn
                if (cand != serverAddr) {
                  withContext(Dispatchers.Main) {
                    onServerAddrChange(cand)
                    prefs.edit().putString("server_addr", cand).apply()
                    onApplyWorker()
                  }
                }
                break
              } else {
                conn.disconnect()
              }
            } catch (e: Exception) {
              lastErr = e
            }
          }

          // Floating host fallback: UDP LAN discovery if all configured hosts failed
          if (activeConn == null) {
            val found = discoverTunnelUrl("")
            if (found.ok && found.publicUrl.isNotBlank()) {
              val baseUrl = RpcService.normalizeBaseUrl(found.publicUrl)
              val conn = (URL("$baseUrl/api/chat").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                doOutput = true
                connectTimeout = 6000
                readTimeout = 300000
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
              }
              conn.outputStream.use { it.write(bodyBytes) }
              activeConn = conn
              withContext(Dispatchers.Main) {
                onServerAddrChange(found.publicUrl)
                prefs.edit().putString("server_addr", found.publicUrl).apply()
                onApplyWorker()
              }
            }
          }

          val conn = activeConn ?: throw (lastErr ?: Exception("Все узлы недоступны"))
          val reader = BufferedReader(InputStreamReader(conn.inputStream, Charsets.UTF_8))
          while (true) {
            val line = reader.readLine() ?: break
            if (!line.startsWith("data: ")) continue
            val obj = JSONObject(line.removePrefix("data: "))
            if (obj.has("queue") && reply.isEmpty()) {
              val qPos = obj.optInt("queue", 1)
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", "⏳ В очереди (позиция $qPos) — сейчас отвечаю другим пользователям...")
              }
            }
            if (obj.has("token")) {
              chunks += 1
              reply += obj.getString("token")
              val cur = reply
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", cur)
              }
            }
            if (obj.optBoolean("done", false)) {
              val el = obj.optDouble("elapsed", (System.nanoTime() - t0) / 1e9)
              val tps = obj.optDouble("tps", if (el > 0) chunks / el else 0.0)
              val toks = obj.optInt("tokens", chunks)
              finalMeta = String.format("%.2f с · %.1f ток/с (%d ток.)", el, tps, toks)
            }
            if (obj.has("error")) {
              reply += "\n[Ошибка: ${obj.getString("error")}]"
            }
          }
          conn.disconnect()
        }
      } catch (e: Exception) {
        if (reply.isBlank()) {
          reply = "[Нет связи с ПК ($serverAddr): ${e.message}]"
        }
      } finally {
        val elapsed = (System.nanoTime() - t0) / 1e9
        val meta = finalMeta.ifEmpty {
          if (chunks > 0) String.format("остановлено · %.2f с · %.1f ток/с (%d ток.)", elapsed, chunks / elapsed.coerceAtLeast(0.01), chunks)
          else ""
        }
        val finalMsgs = withUser + ChatMsg("assistant", reply.trim(), meta)
        messages = finalMsgs
        persistCurrent(finalMsgs)
        isGenerating = false
      }
    }
  }

  LaunchedEffect(messages.size) {
    if (messages.isNotEmpty()) {
      listState.animateScrollToItem(messages.lastIndex)
    }
  }

  ModalNavigationDrawer(
    drawerState = drawerState,
    gesturesEnabled = settingsProgress < 0.05f,
    drawerContent = {
      ModalDrawerSheet(
        drawerContainerColor = p.elevated,
        modifier = Modifier.width(295.dp)
      ) {
        Column(
          modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(16.dp),
          verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
          Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
          ) {
            Text("Чаты", fontSize = 17.sp, fontWeight = FontWeight.Bold, color = p.text)
            Button(
              onClick = {
                startNewChat()
                scope.launch { drawerState.close() }
              },
              contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
              colors = ButtonDefaults.buttonColors(containerColor = p.accent),
              shape = RoundedCornerShape(10.dp)
            ) {
              Text("+ Новый", fontSize = 12.5.sp, color = Color.White)
            }
          }

          HorizontalDivider(color = p.border)

          LazyColumn(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(6.dp)
          ) {
            if (savedChats.isEmpty()) {
              item {
                Text(
                  "История пока пуста. Все чаты хранятся локально на этом телефоне.",
                  fontSize = 13.sp,
                  color = p.muted,
                  modifier = Modifier.padding(vertical = 8.dp)
                )
              }
            } else {
              items(savedChats, key = { it.id }) { chat ->
                val active = chat.id == currentChatId
                Row(
                  modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(if (active) p.accentSoft else Color.Transparent)
                    .clickable {
                      genJob?.cancel()
                      isGenerating = false
                      currentChatId = chat.id
                      messages = chat.messages
                      scope.launch { drawerState.close() }
                    }
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                  verticalAlignment = Alignment.CenterVertically
                ) {
                  Text(
                    chat.title,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    fontSize = 13.5.sp,
                    color = p.text,
                    modifier = Modifier.weight(1f)
                  )
                  Text(
                    "✕",
                    fontSize = 13.sp,
                    color = p.muted,
                    modifier = Modifier
                      .clickable {
                        val delId = chat.id
                        savedChats = savedChats.filterNot { it.id == delId }
                        ChatStorage.save(context, savedChats, authUsername)
                        scope.launch { deleteChatOnServer(serverAddr, authToken, delId) }
                        if (currentChatId == delId) startNewChat()
                      }
                      .padding(horizontal = 6.dp)
                  )
                }
              }
            }
          }

          HorizontalDivider(color = p.border)
          if (authUsername.isNotBlank()) {
            Row(
              modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(p.surface)
                .padding(horizontal = 12.dp, vertical = 8.dp),
              horizontalArrangement = Arrangement.SpaceBetween,
              verticalAlignment = Alignment.CenterVertically
            ) {
              Text("@$authUsername", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = p.accentText)
              Text(
                "Выйти",
                fontSize = 12.sp,
                color = p.muted,
                modifier = Modifier.clickable {
                  scope.launch { drawerState.close() }
                  onLogout()
                }
              )
            }
          }
          OutlinedButton(
            onClick = {
              fbStatus = null
              showFeedback = true
              scope.launch { drawerState.close() }
            },
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier.fillMaxWidth()
          ) {
            Text("✉ Обратная связь", fontSize = 13.sp, color = p.text)
          }
          Text(
            "Воркер: $tunnelStatus",
            fontSize = 11.5.sp,
            color = if (isWorkerRunning) p.accentText else p.muted
          )
        }
      }
    }
  ) {
    if (showFeedback) {
      AlertDialog(
        onDismissRequest = { if (!fbSending) showFeedback = false },
        containerColor = p.elevated,
        title = { Text("Обратная связь", color = p.text, fontWeight = FontWeight.Bold) },
        text = {
          Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(
              "Нашли ошибку или есть идея? Напишите нам — сообщение сохранится на сервере.",
              fontSize = 12.5.sp,
              color = p.muted
            )
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
              listOf("Идея", "Ошибка", "Скорость", "Другое").forEach { cat ->
                val sel = fbCategory == cat
                Box(
                  modifier = Modifier
                    .clip(RoundedCornerShape(999.dp))
                    .background(if (sel) p.accentSoft else p.surface)
                    .border(1.dp, if (sel) p.accent else p.border, RoundedCornerShape(999.dp))
                    .clickable { fbCategory = cat }
                    .padding(horizontal = 9.dp, vertical = 5.dp)
                ) {
                  Text(cat, fontSize = 11.5.sp, color = if (sel) p.accentText else p.text)
                }
              }
            }
            OutlinedTextField(
              value = fbContact,
              onValueChange = { fbContact = it },
              label = { Text("Контакт (необязательно)") },
              singleLine = true,
              modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
              value = fbMessage,
              onValueChange = { fbMessage = it },
              label = { Text("Сообщение") },
              minLines = 3,
              maxLines = 5,
              modifier = Modifier.fillMaxWidth()
            )
            fbStatus?.let { (ok, msg) ->
              Text(msg, fontSize = 12.sp, color = if (ok) p.accentText else p.danger)
            }
          }
        },
        confirmButton = {
          Button(
            enabled = !fbSending,
            colors = ButtonDefaults.buttonColors(containerColor = p.accent),
            onClick = {
              val trimmed = fbMessage.trim()
              if (trimmed.isEmpty()) {
                fbStatus = false to "Напишите сообщение."
                return@Button
              }
              scope.launch {
                fbSending = true
                fbStatus = null
                val res = sendFeedbackToServer(serverAddr, authToken, authUsername, fbCategory, fbContact.trim(), trimmed)
                fbStatus = res
                fbSending = false
                if (res.first) {
                  fbMessage = ""
                  delay(900)
                  showFeedback = false
                }
              }
            }
          ) {
            Text(if (fbSending) "Отправка..." else "Отправить", color = Color.White)
          }
        },
        dismissButton = {
          TextButton(enabled = !fbSending, onClick = { showFeedback = false }) {
            Text("Закрыть", color = p.muted)
          }
        }
      )
    }
    BoxWithConstraints(
      modifier = Modifier
        .fillMaxSize()
        .background(p.bg)
    ) {
      val widthPx = with(LocalDensity.current) { maxWidth.toPx() }.coerceAtLeast(1f)

      Column(
        modifier = Modifier
          .fillMaxSize()
          .windowInsetsPadding(WindowInsets.systemBars)
      ) {
        // Top bar: ☰ (left) + murr / Личный ИИ-помощник + (+ новый чат) + spacer for morphing ⚙/→ (right)
        Row(
          modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
          verticalAlignment = Alignment.CenterVertically,
          horizontalArrangement = Arrangement.SpaceBetween
        ) {
          Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(
              modifier = Modifier
                .size(38.dp)
                .clip(CircleShape)
                .clickable { scope.launch { drawerState.open() } },
              contentAlignment = Alignment.Center
            ) {
              Text("☰", fontSize = 20.sp, color = p.text)
            }
            Column {
              Text("murr AI", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = p.text, lineHeight = 20.sp)
              Text("Личный ИИ-помощник", fontSize = 11.5.sp, color = p.muted, lineHeight = 14.sp)
            }
          }

          Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
          ) {
            Column(
              modifier = Modifier
                .alpha((1f - settingsProgress * 2.2f).coerceIn(0f, 1f))
                .clip(RoundedCornerShape(12.dp))
                .clickable(enabled = settingsProgress < 0.2f) { startNewChat() }
                .padding(horizontal = 6.dp, vertical = 2.dp),
              horizontalAlignment = Alignment.CenterHorizontally,
              verticalArrangement = Arrangement.spacedBy(2.dp)
            ) {
              Box(
                modifier = Modifier
                  .size(24.dp)
                  .clip(CircleShape)
                  .background(p.surface)
                  .border(1.dp, p.border, CircleShape),
                contentAlignment = Alignment.Center
              ) {
                Text("+", fontSize = 16.sp, color = p.text, lineHeight = 16.sp)
              }
              Text("новый чат", fontSize = 9.5.sp, color = p.muted, lineHeight = 11.sp)
            }
            Spacer(modifier = Modifier.size(38.dp))
          }
        }

      // Main content
      LazyColumn(
        state = listState,
        modifier = Modifier
          .weight(1f)
          .fillMaxWidth()
          .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        contentPadding = PaddingValues(vertical = 10.dp)
      ) {
        if (messages.isEmpty()) {
          item {
            Column(
              modifier = Modifier.fillMaxWidth(),
              verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
              Spacer(modifier = Modifier.height(6.dp))
              Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
              ) {
                MurrCatLogo(size = 44.dp, accent = p.accent, eyeColor = p.bg)
                Row(
                  modifier = Modifier
                    .clip(RoundedCornerShape(999.dp))
                    .background(p.accentSoft)
                    .padding(horizontal = 12.dp, vertical = 6.dp),
                  verticalAlignment = Alignment.CenterVertically,
                  horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                  Box(modifier = Modifier.size(7.dp).clip(CircleShape).background(p.accent))
                  Text("Рядом, когда нужно", fontSize = 12.sp, color = p.accentText, fontWeight = FontWeight.Medium)
                }
              }

              Text(
                "Меньше рутины.\nБольше идей.",
                fontSize = 29.sp,
                fontWeight = FontWeight.Bold,
                lineHeight = 34.sp,
                color = p.text
              )
              Text(
                "Спросите, придумайте, разберитесь.\nА я помогу найти простое решение.",
                fontSize = 14.sp,
                lineHeight = 20.sp,
                color = p.muted
              )

              Text(
                "С ЧЕГО НАЧНЁМ?",
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 0.8.sp,
                color = p.muted
              )

              Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                StarterCard(
                  p = p,
                  icon = "✎",
                  title = "Написать текст",
                  sub = "От письма до поста",
                  modifier = Modifier.weight(1f),
                  onClick = { sendMessage("Помоги написать короткое и живое сообщение другу") }
                )
                StarterCard(
                  p = p,
                  icon = "💡",
                  title = "Найти идею",
                  sub = "Свежий взгляд на всё",
                  modifier = Modifier.weight(1f),
                  onClick = { sendMessage("Подкинь 5 необычных идей для пет-проекта") }
                )
              }

              if (savedChats.isNotEmpty()) {
                val last = savedChats.first()
                Row(
                  modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(p.elevated)
                    .border(1.dp, p.border, RoundedCornerShape(16.dp))
                    .clickable {
                      currentChatId = last.id
                      messages = last.messages
                    }
                    .padding(14.dp),
                  verticalAlignment = Alignment.CenterVertically,
                  horizontalArrangement = Arrangement.SpaceBetween
                ) {
                  Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier.weight(1f)
                  ) {
                    Box(
                      modifier = Modifier
                        .size(34.dp)
                        .clip(CircleShape)
                        .background(p.accentSoft),
                      contentAlignment = Alignment.Center
                    ) {
                      Text("💬", fontSize = 15.sp)
                    }
                    Column(modifier = Modifier.weight(1f)) {
                      Text(last.title, maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                      Text("Продолжить последний диалог", fontSize = 12.sp, color = p.muted)
                    }
                  }
                  Text("→", fontSize = 17.sp, color = p.muted)
                }
              }
            }
          }
        } else {
          items(messages) { msg ->
            val isUser = msg.role == "user"
            if (isUser) {
              Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                Box(
                  modifier = Modifier
                    .widthIn(max = 300.dp)
                    .clip(RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                    .background(p.userBubble)
                    .padding(horizontal = 14.dp, vertical = 11.dp)
                ) {
                  SelectionContainer {
                    Text(msg.content, fontSize = 14.5.sp, lineHeight = 20.sp, color = p.userText)
                  }
                }
              }
            } else {
              var copied by remember(msg.content) { mutableStateOf(false) }
              Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                  MurrCatLogo(size = 18.dp, accent = p.accent, eyeColor = p.bg)
                  Text("murr AI", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  Text("· На вашей стороне", fontSize = 12.sp, color = p.muted)
                }
                SelectionContainer {
                  Text(
                    text = msg.content.ifEmpty { "..." },
                    fontSize = 14.5.sp,
                    lineHeight = 21.sp,
                    color = p.text
                  )
                }
                if (msg.content.isNotEmpty()) {
                  HorizontalDivider(color = p.border)
                  Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                  ) {
                    Box(
                      modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .background(p.elevated)
                        .border(1.dp, if (copied) p.accent else p.border, RoundedCornerShape(8.dp))
                        .clickable {
                          val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                          cm.setPrimaryClip(ClipData.newPlainText("murr AI", msg.content))
                          copied = true
                          scope.launch {
                            delay(1500)
                            copied = false
                          }
                        }
                        .padding(horizontal = 10.dp, vertical = 5.dp)
                    ) {
                      Text(
                        text = if (copied) "✓ Скопировано" else "⧉ Копировать",
                        fontSize = 11.5.sp,
                        color = if (copied) p.accentText else p.muted
                      )
                    }
                    if (msg.meta.isNotEmpty()) {
                      Text(msg.meta, fontSize = 11.sp, color = p.muted)
                    }
                  }
                }
              }
            }
          }
        }
      }

      // Bottom composer card (murr style)
      Column(
        modifier = Modifier
          .fillMaxWidth()
          .padding(horizontal = 14.dp, vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally
      ) {
        updateInfo?.let { (ver, dlUrl) ->
          Row(
            modifier = Modifier
              .fillMaxWidth()
              .padding(bottom = 6.dp)
              .clip(RoundedCornerShape(12.dp))
              .background(p.accentSoft)
              .border(1.dp, p.accent, RoundedCornerShape(12.dp))
              .clickable {
                try {
                  context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(dlUrl)))
                } catch (_: Exception) {}
              }
              .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
          ) {
            Text("Доступно обновление murr AI v$ver", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = p.accentText)
            Text("↓ Скачать", fontSize = 12.5.sp, fontWeight = FontWeight.Bold, color = p.accentText)
          }
        }
        attachedFile?.let { (fname, fcontent) ->
          Row(
            modifier = Modifier
              .fillMaxWidth()
              .padding(bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically
          ) {
            Row(
              modifier = Modifier
                .clip(RoundedCornerShape(999.dp))
                .background(p.elevated)
                .border(1.dp, p.border, RoundedCornerShape(999.dp))
                .padding(horizontal = 10.dp, vertical = 5.dp),
              verticalAlignment = Alignment.CenterVertically,
              horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
              Text("📄 $fname (${maxOf(1, fcontent.length / 1024)} КБ)", fontSize = 12.sp, color = p.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
              Text(
                "✕",
                fontSize = 12.sp,
                color = p.muted,
                modifier = Modifier.clickable { attachedFile = null }.padding(horizontal = 2.dp)
              )
            }
          }
        }
        Row(
          modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(p.elevated)
            .border(1.dp, p.border, RoundedCornerShape(20.dp))
            .padding(start = 8.dp, end = 10.dp, top = 6.dp, bottom = 6.dp),
          verticalAlignment = Alignment.Bottom,
          horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
          Box(
            modifier = Modifier
              .padding(bottom = 8.dp)
              .size(36.dp)
              .clip(RoundedCornerShape(10.dp))
              .background(p.surface)
              .border(1.dp, p.border, RoundedCornerShape(10.dp))
              .clickable { filePickerLauncher.launch(arrayOf("text/*", "application/json", "application/xml", "*/*")) },
            contentAlignment = Alignment.Center
          ) {
            Text("📎", fontSize = 16.sp)
          }
          OutlinedTextField(
            value = inputText,
            onValueChange = { inputText = it },
            placeholder = { Text("Спросите или прикрепите файл...", color = p.muted, fontSize = 14.5.sp) },
            maxLines = 4,
            colors = OutlinedTextFieldDefaults.colors(
              focusedBorderColor = Color.Transparent,
              unfocusedBorderColor = Color.Transparent,
              focusedContainerColor = Color.Transparent,
              unfocusedContainerColor = Color.Transparent,
              focusedTextColor = p.text,
              unfocusedTextColor = p.text,
            ),
            modifier = Modifier.weight(1f)
          )
          Box(modifier = Modifier.padding(bottom = 8.dp)) {
            if (isGenerating) {
              Box(
                modifier = Modifier
                  .size(38.dp)
                  .clip(CircleShape)
                  .background(p.danger)
                  .clickable { genJob?.cancel() },
                contentAlignment = Alignment.Center
              ) {
                Text("■", fontSize = 14.sp, color = Color.White)
              }
            } else {
              Box(
                modifier = Modifier
                  .size(38.dp)
                  .clip(CircleShape)
                  .background(p.accent)
                  .clickable { sendMessage(inputText) },
                contentAlignment = Alignment.Center
              ) {
                Text("↑", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Color.White)
              }
            }
          }
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
          "ИИ может ошибаться. Важное лучше проверить.",
          fontSize = 11.sp,
          color = p.muted,
          textAlign = TextAlign.Center
        )
      }
      }

      // Right-edge swipe trigger to smoothly pull open full-screen settings
      if (settingsProgress < 0.05f && !drawerState.isOpen) {
        Box(
          modifier = Modifier
            .align(Alignment.CenterEnd)
            .fillMaxHeight()
            .width(34.dp)
            .pointerInput(widthPx) {
              detectHorizontalDragGestures(
                onDragEnd = {
                  scope.launch {
                    if (settingsAnim.value > 0.22f) settingsAnim.animateTo(1f, settingsSpring)
                    else settingsAnim.animateTo(0f, settingsSpring)
                  }
                },
                onDragCancel = {
                  scope.launch { settingsAnim.animateTo(0f, settingsSpring) }
                },
                onHorizontalDrag = { _, dragAmount ->
                  val next = (settingsAnim.value - dragAmount / widthPx).coerceIn(0f, 1f)
                  scope.launch { settingsAnim.snapTo(next) }
                }
              )
            }
        )
      }

      // Dim backdrop behind sliding settings screen
      if (settingsProgress > 0.005f) {
        Box(
          modifier = Modifier
            .fillMaxSize()
            .background(Color.Black.copy(alpha = 0.35f * settingsProgress))
        )
      }

      // Full-screen right-swipe Settings panel
      if (settingsProgress > 0.005f) {
        Column(
          modifier = Modifier
            .fillMaxSize()
            .offset { IntOffset(((1f - settingsProgress) * widthPx).roundToInt(), 0) }
            .background(p.bg)
            .pointerInput(widthPx) {
              detectHorizontalDragGestures(
                onDragEnd = {
                  scope.launch {
                    if (settingsAnim.value < 0.78f) settingsAnim.animateTo(0f, settingsSpring)
                    else settingsAnim.animateTo(1f, settingsSpring)
                  }
                },
                onDragCancel = {
                  scope.launch { settingsAnim.animateTo(1f, settingsSpring) }
                },
                onHorizontalDrag = { _, dragAmount ->
                  val next = (settingsAnim.value - dragAmount / widthPx).coerceIn(0f, 1f)
                  scope.launch { settingsAnim.snapTo(next) }
                }
              )
            }
            .windowInsetsPadding(WindowInsets.systemBars)
        ) {
          Row(
            modifier = Modifier
              .fillMaxWidth()
              .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
          ) {
            Column {
              Text("Настройки", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = p.text, lineHeight = 22.sp)
              Text("Свайпните вправо или нажмите →", fontSize = 11.5.sp, color = p.muted, lineHeight = 14.sp)
            }
            Spacer(modifier = Modifier.size(38.dp))
          }

          HorizontalDivider(color = p.border)

          Column(
            modifier = Modifier
              .weight(1f)
              .fillMaxWidth()
              .verticalScroll(rememberScrollState())
              .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
          ) {
            // Theme card
            Card(
              colors = CardDefaults.cardColors(containerColor = p.elevated),
              shape = RoundedCornerShape(16.dp),
              modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, p.border, RoundedCornerShape(16.dp))
            ) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Тема оформления", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                  Button(
                    onClick = { onSetDarkTheme(false) },
                    colors = ButtonDefaults.buttonColors(
                      containerColor = if (!p.isDark) p.accent else p.surface,
                      contentColor = if (!p.isDark) Color.White else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Светлая", fontSize = 13.sp) }
                  Button(
                    onClick = { onSetDarkTheme(true) },
                    colors = ButtonDefaults.buttonColors(
                      containerColor = if (p.isDark) p.accent else p.surface,
                      contentColor = if (p.isDark) Color.White else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Тёмная", fontSize = 13.sp) }
                }
              }
            }

            // Pool Memory Tracker card (VRAM + RAM)
            Card(
              colors = CardDefaults.cardColors(containerColor = p.elevated),
              shape = RoundedCornerShape(16.dp),
              modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, p.border, RoundedCornerShape(16.dp))
            ) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                  modifier = Modifier.fillMaxWidth(),
                  horizontalArrangement = Arrangement.SpaceBetween,
                  verticalAlignment = Alignment.CenterVertically
                ) {
                  Text("Пул памяти сети", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  Text(
                    text = if (poolStats != null) "Узлов онлайн: ${poolStats!!.nodesOnline}" else "Нет данных",
                    fontSize = 11.5.sp,
                    color = p.muted
                  )
                }
                Row(
                  modifier = Modifier.fillMaxWidth(),
                  horizontalArrangement = Arrangement.SpaceBetween,
                  verticalAlignment = Alignment.Bottom
                ) {
                  Text("Всего в пуле", fontSize = 12.sp, color = p.muted)
                  Text(
                    text = poolStats?.let { formatMemGb(it.totalMb) } ?: "—",
                    fontSize = 17.sp,
                    fontWeight = FontWeight.Bold,
                    color = p.accentText
                  )
                }
                val total = (poolStats?.totalMb ?: 1).coerceAtLeast(1)
                val vramFrac = ((poolStats?.vramMb ?: 0).toFloat() / total.toFloat()).coerceIn(0f, 1f)
                val ramFrac = (1f - vramFrac).coerceIn(0f, 1f)
                Row(
                  modifier = Modifier
                    .fillMaxWidth()
                    .height(8.dp)
                    .clip(RoundedCornerShape(999.dp))
                    .background(p.surface)
                ) {
                  if (vramFrac > 0.01f) {
                    Box(modifier = Modifier.weight(vramFrac).fillMaxHeight().background(p.accent))
                  }
                  if (ramFrac > 0.01f) {
                    Box(modifier = Modifier.weight(ramFrac).fillMaxHeight().background(Color(0xFF5B9BD5)))
                  }
                }
                Row(
                  modifier = Modifier.fillMaxWidth(),
                  horizontalArrangement = Arrangement.SpaceBetween
                ) {
                  Text("● VRAM: ${poolStats?.let { formatMemGb(it.vramMb) } ?: "—"}", fontSize = 12.sp, color = p.text)
                  Text("● ОЗУ: ${poolStats?.let { formatMemGb(it.ramMb) } ?: "—"}", fontSize = 12.sp, color = p.text)
                }
              }
            }

            // Node & Tunnel card
            Card(
              colors = CardDefaults.cardColors(containerColor = p.elevated),
              shape = RoundedCornerShape(16.dp),
              modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, p.border, RoundedCornerShape(16.dp))
            ) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Узел нейросети", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                OutlinedTextField(
                  value = serverAddr,
                  onValueChange = { onServerAddrChange(it); settingsCheckStatus = null },
                  label = { Text("Ссылка Cloudflare или IP:ПОРТ ПК", fontSize = 12.sp) },
                  singleLine = true,
                  shape = RoundedCornerShape(12.dp),
                  textStyle = LocalTextStyle.current.copy(fontSize = 13.sp),
                  modifier = Modifier.fillMaxWidth()
                )

                OutlinedTextField(
                  value = backupHosts,
                  onValueChange = {
                    backupHosts = it
                    prefs.edit().putString("backup_hosts", it).apply()
                  },
                  label = { Text("Резервные узлы (подвижный хост)", fontSize = 12.sp) },
                  placeholder = { Text("host2.trycloudflare.com, 192.168.0.15:7860", fontSize = 12.sp) },
                  singleLine = true,
                  shape = RoundedCornerShape(12.dp),
                  textStyle = LocalTextStyle.current.copy(fontSize = 12.5.sp),
                  modifier = Modifier.fillMaxWidth()
                )

                OutlinedTextField(
                  value = systemPrompt,
                  onValueChange = {
                    systemPrompt = it
                    prefs.edit().putString("system_prompt", it).apply()
                  },
                  label = { Text("Системный промпт (характер murr AI)", fontSize = 12.sp) },
                  placeholder = { Text("Оставьте пустым для стандартного...", fontSize = 12.sp) },
                  minLines = 2,
                  maxLines = 4,
                  shape = RoundedCornerShape(12.dp),
                  textStyle = LocalTextStyle.current.copy(fontSize = 12.5.sp),
                  modifier = Modifier.fillMaxWidth()
                )

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                  OutlinedButton(
                    enabled = !settingsChecking,
                    onClick = {
                      scope.launch {
                        settingsChecking = true
                        val res = checkServerConnection(serverAddr)
                        if (res.pool != null) poolStats = res.pool
                        if (res.ok && res.publicUrl.isNotBlank() && !serverAddr.contains("trycloudflare.com")) {
                          onServerAddrChange(res.publicUrl)
                        }
                        settingsCheckStatus = res.ok to res.message
                        settingsChecking = false
                      }
                    },
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text(if (settingsChecking) "..." else "Проверить", fontSize = 12.5.sp) }

                  OutlinedButton(
                    enabled = !settingsChecking,
                    onClick = {
                      scope.launch {
                        settingsChecking = true
                        val res = discoverTunnelUrl(serverAddr)
                        if (res.ok && res.publicUrl.isNotBlank()) onServerAddrChange(res.publicUrl)
                        settingsCheckStatus = res.ok to res.message
                        settingsChecking = false
                      }
                    },
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Найти туннель", fontSize = 12.5.sp) }
                }

                settingsCheckStatus?.let { (ok, msg) ->
                  Text(
                    text = (if (ok) "✓ " else "✕ ") + msg,
                    fontSize = 12.sp,
                    color = if (ok) p.accentText else p.danger
                  )
                }
              }
            }

            // Worker & RAM/CPU card
            Card(
              colors = CardDefaults.cardColors(containerColor = p.elevated),
              shape = RoundedCornerShape(16.dp),
              modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, p.border, RoundedCornerShape(16.dp))
            ) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Column {
                  Text("Выделяемые ресурсы", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  Text(tunnelStatus, fontSize = 12.sp, color = if (isWorkerRunning) p.accentText else p.muted)
                }

                HorizontalDivider(color = p.border)
                Column {
                  Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Выделить ОЗУ", fontSize = 12.5.sp, color = p.muted)
                    Text("$allocRamMb МБ", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  }
                  Slider(
                    value = allocRamMb.toFloat(),
                    onValueChange = { onRamChange((it / 128f).roundToInt() * 128) },
                    valueRange = 256f..maxAllocMb.toFloat().coerceAtLeast(512f)
                  )
                }
                Column {
                  Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text("Потоки CPU", fontSize = 12.5.sp, color = p.muted)
                    Text("$allocThreads из $maxCores", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  }
                  Slider(
                    value = allocThreads.toFloat(),
                    onValueChange = { onThreadsChange(it.roundToInt().coerceIn(1, maxCores)) },
                    valueRange = 1f..maxCores.toFloat().coerceAtLeast(1f)
                  )
                }

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                  Button(
                    onClick = { onApplyWorker() },
                    colors = ButtonDefaults.buttonColors(containerColor = p.accent),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Применить", fontSize = 13.sp, color = Color.White) }
                  OutlinedButton(
                    onClick = { showLogs = true },
                    shape = RoundedCornerShape(11.dp)
                  ) { Text("Лог", fontSize = 13.sp) }
                }
              }
            }
          }
        }
      }

      // Floating top-right morphing button: ⚙ (settings closed) <-> → (settings open)
      Box(
        modifier = Modifier
          .align(Alignment.TopEnd)
          .windowInsetsPadding(WindowInsets.systemBars)
          .padding(horizontal = 16.dp, vertical = 14.dp)
          .size(38.dp)
          .clip(CircleShape)
          .background(p.accentSoft)
          .clickable {
            if (settingsProgress < 0.5f) openSettings() else closeSettings()
          },
        contentAlignment = Alignment.Center
      ) {
        MorphingSettingsArrowIcon(
          progress = settingsProgress,
          color = p.accentText,
          size = 20.dp
        )
      }
    }
  }

  if (showLogs) {
    AlertDialog(
      onDismissRequest = { showLogs = false },
      containerColor = p.elevated,
      confirmButton = { TextButton(onClick = { showLogs = false }) { Text("Закрыть", color = p.accentText) } },
      title = { Text("Лог воркера и туннеля", color = p.text) },
      text = {
        LazyColumn(modifier = Modifier.heightIn(max = 320.dp)) {
          items(logs) { line ->
            Text(line, fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = p.text)
          }
        }
      }
    )
  }
}

@Composable
private fun MorphingSettingsArrowIcon(
  progress: Float,
  color: Color,
  size: Dp,
) {
  val t = progress.coerceIn(0f, 1f)
  Canvas(modifier = Modifier.size(size)) {
    val cx = this.size.width / 2f
    val cy = this.size.height / 2f
    val r = this.size.minDimension / 2f
    val strokeW = r * 0.19f

    // Gear layer: rotates 0 -> 90 deg, scales 1 -> 0.55, fades out cleanly
    val gearAlpha = (1f - t * 1.45f).coerceIn(0f, 1f)
    if (gearAlpha > 0.01f) {
      val gearColor = color.copy(alpha = gearAlpha)
      val gearScale = 1f - 0.42f * t
      rotate(degrees = 90f * t, pivot = Offset(cx, cy)) {
        scale(scale = gearScale, pivot = Offset(cx, cy)) {
          // Outer ring
          drawCircle(
            color = gearColor,
            radius = r * 0.54f,
            center = Offset(cx, cy),
            style = Stroke(width = strokeW)
          )
          // Inner hole
          drawCircle(
            color = gearColor,
            radius = r * 0.22f,
            center = Offset(cx, cy),
            style = Stroke(width = strokeW * 0.85f)
          )
          // 8 teeth
          for (i in 0 until 8) {
            val angle = i * (PI / 4.0)
            val x1 = cx + (r * 0.58f * cos(angle)).toFloat()
            val y1 = cy + (r * 0.58f * sin(angle)).toFloat()
            val x2 = cx + (r * 0.86f * cos(angle)).toFloat()
            val y2 = cy + (r * 0.86f * sin(angle)).toFloat()
            drawLine(
              color = gearColor,
              start = Offset(x1, y1),
              end = Offset(x2, y2),
              strokeWidth = strokeW * 1.15f,
              cap = StrokeCap.Round
            )
          }
        }
      }
    }

    // Right-arrow layer: rotates -90 -> 0 deg, scales 0.55 -> 1, fades in cleanly
    val arrowAlpha = ((t - 0.30f) / 0.70f).coerceIn(0f, 1f)
    if (arrowAlpha > 0.01f) {
      val arrowColor = color.copy(alpha = arrowAlpha)
      val arrowScale = 0.58f + 0.42f * t
      rotate(degrees = -90f * (1f - t), pivot = Offset(cx, cy)) {
        scale(scale = arrowScale, pivot = Offset(cx, cy)) {
          // Horizontal shaft
          drawLine(
            color = arrowColor,
            start = Offset(cx - r * 0.65f, cy),
            end = Offset(cx + r * 0.62f, cy),
            strokeWidth = strokeW * 1.05f,
            cap = StrokeCap.Round
          )
          // Right chevron head
          val head = Path().apply {
            moveTo(cx + r * 0.14f, cy - r * 0.46f)
            lineTo(cx + r * 0.66f, cy)
            lineTo(cx + r * 0.14f, cy + r * 0.46f)
          }
          drawPath(
            path = head,
            color = arrowColor,
            style = Stroke(width = strokeW * 1.05f, cap = StrokeCap.Round, join = StrokeJoin.Round)
          )
        }
      }
    }
  }
}

@Composable
private fun StarterCard(
  p: MurrPalette,
  icon: String,
  title: String,
  sub: String,
  modifier: Modifier = Modifier,
  onClick: () -> Unit
) {
  Column(
    modifier = modifier
      .clip(RoundedCornerShape(16.dp))
      .background(p.elevated)
      .border(1.dp, p.border, RoundedCornerShape(16.dp))
      .clickable(onClick = onClick)
      .padding(14.dp),
    verticalArrangement = Arrangement.spacedBy(6.dp)
  ) {
    Text(icon, fontSize = 17.sp, color = p.accentText)
    Text(title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = p.text)
    Text(sub, fontSize = 12.sp, color = p.muted)
  }
}
