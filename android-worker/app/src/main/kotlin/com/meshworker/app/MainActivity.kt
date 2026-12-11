package com.meshworker.app

import android.Manifest
import android.app.Activity
import android.app.ActivityManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.util.Base64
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
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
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
import java.io.ByteArrayOutputStream
import java.io.InputStreamReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL
import java.util.Locale
import kotlin.math.roundToInt

data class MurrPalette(
  val isDark: Boolean,
  val isLiquid: Boolean,
  val bg: Color,
  val elevated: Color,
  val surface: Color,
  val userBubble: Color,
  val userText: Color,
  val accent: Color,
  val accentSoft: Color,
  val accentText: Color,
  val ctaBg: Color,
  val ctaFg: Color,
  val border: Color,
  val text: Color,
  val muted: Color,
  val danger: Color,
)

private val MurrDark = MurrPalette(
  isDark = true,
  isLiquid = false,
  bg = Color(0xFF070908),
  elevated = Color(0xFF101514),
  surface = Color(0xFF171F1D),
  userBubble = Color(0xFF142824),
  userText = Color(0xFFE6F2EF),
  accent = Color(0xFF2F8476),
  accentSoft = Color(0xFF152925),
  accentText = Color(0xFF7CD4C4),
  ctaBg = Color(0xFF2F8476),
  ctaFg = Color.White,
  border = Color(0x18FFFFFF),
  text = Color(0xFFEEF4F2),
  muted = Color(0xFF879893),
  danger = Color(0xFFE55B67),
)

private val MurrLight = MurrPalette(
  isDark = false,
  isLiquid = false,
  bg = Color(0xFFF6FAF9),
  elevated = Color(0xFFFFFFFF),
  surface = Color(0xFFE9F2F0),
  userBubble = Color(0xFFDFF0EC),
  userText = Color(0xFF152824),
  accent = Color(0xFF2C7A6E),
  accentSoft = Color(0xFFE2F1EE),
  accentText = Color(0xFF216359),
  ctaBg = Color(0xFF2C7A6E),
  ctaFg = Color.White,
  border = Color(0xFFE0EBE8),
  text = Color(0xFF151F1D),
  muted = Color(0xFF677975),
  danger = Color(0xFFD94854),
)

private val MurrLiquidDark = MurrPalette(
  isDark = true,
  isLiquid = true,
  bg = Color(0xFF091712),
  elevated = Color(0xB2142B22),
  surface = Color(0x99203E32),
  userBubble = Color(0xB8183B2E),
  userText = Color(0xFFEDF7F1),
  accent = Color(0xFF2B7A5D),
  accentSoft = Color(0x33B5D9BF),
  accentText = Color(0xFFB5E4C3),
  ctaBg = Color(0xFFB5D9BF),
  ctaFg = Color(0xFF10261E),
  border = Color(0x33B5D9BF),
  text = Color(0xFFF2F8F4),
  muted = Color(0xFF93B2A1),
  danger = Color(0xFFE55B67),
)

private val MurrLiquidLight = MurrPalette(
  isDark = false,
  isLiquid = true,
  bg = Color(0xFFE8F2EA),
  elevated = Color(0xCCF6FBF7),
  surface = Color(0xB3EBF5EE),
  userBubble = Color(0xDDF4FAF6),
  userText = Color(0xFF162B23),
  accent = Color(0xFF1A4536),
  accentSoft = Color(0x1E1A4536),
  accentText = Color(0xFF1A4536),
  ctaBg = Color(0xFF1A4536),
  ctaFg = Color.White,
  border = Color(0x281A4536),
  text = Color(0xFF15251F),
  muted = Color(0xFF537063),
  danger = Color(0xFFD94854),
)

@Composable
fun LiquidWaveBackdrop(isDark: Boolean, modifier: Modifier = Modifier) {
  val grad = if (isDark) {
    listOf(Color(0xFF091712), Color(0xFF0F231C), Color(0xFF132A21))
  } else {
    listOf(Color(0xFFF0F7F1), Color(0xFFE4F0E7), Color(0xFFD4E6D9))
  }
  Box(
    modifier = modifier.background(Brush.linearGradient(grad))
  ) {
    Canvas(modifier = Modifier.fillMaxSize()) {
      val w = size.width
      val h = size.height
      val wave1 = Path().apply {
        moveTo(-w * 0.1f, h * 0.72f)
        cubicTo(w * 0.25f, h * 0.48f, w * 0.65f, h * 0.85f, w * 1.15f, h * 0.35f)
        lineTo(w * 1.15f, h * 1.1f)
        lineTo(-w * 0.1f, h * 1.1f)
        close()
      }
      val wave2 = Path().apply {
        moveTo(-w * 0.1f, h * 0.25f)
        cubicTo(w * 0.3f, h * 0.08f, w * 0.7f, h * 0.42f, w * 1.1f, h * 0.16f)
        lineTo(w * 1.1f, -h * 0.1f)
        lineTo(-w * 0.1f, -h * 0.1f)
        close()
      }
      if (isDark) {
        drawPath(wave1, color = Color(0x22235946))
        drawPath(wave2, color = Color(0x1AB5D9BF))
      } else {
        drawPath(wave1, color = Color(0x38FFFFFF))
        drawPath(wave2, color = Color(0x22235946))
      }
    }
  }
}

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
  val hostGpu: String = "",
  val strategy: String = "",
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
          hostGpu = poolObj.optString("host_gpu", ""),
          strategy = poolObj.optString("strategy", ""),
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
  // 1. Глобальный облачный маяк строго по свежести (сразу подхватывает свежий Kaggle Cloudflare!)
  val beaconUrls = RpcService.fetchBeaconUrls()
  for (bu in beaconUrls) {
    val chk = checkServerConnection(bu)
    if (chk.ok) {
      val chosen = if (bu.startsWith("http://")) bu else chk.publicUrl.ifBlank { bu }
      return@withContext CheckResult(true, "Найден активный туннель через облачный маяк", chosen, chk.pool, chk.peers)
    }
  }

  // 2. Встроенный Tailscale P2P (резервный прямой канал к домашнему ПК)
  if (context != null) {
    TsnetBridge.ensureStarted(context.applicationContext)
  }
  if (TsnetBridge.waitReady(6000L)) {
    val chk = checkServerConnection(TsnetBridge.LOCAL_URL)
    if (chk.ok) {
      return@withContext CheckResult(true, "Встроенный Tailscale P2P активен", TsnetBridge.LOCAL_URL, chk.pool, chk.peers)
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

private data class AttachedImage(
  val name: String,
  val dataUri: String,
  val preview: Bitmap?,
)

private data class UserFeedbackItem(
  val id: String,
  val category: String,
  val message: String,
  val timestamp: String,
  val adminReply: String,
  val adminReplyAt: String,
)

private data class ApiKeyItem(
  val key: String,
  val label: String,
  val requestsCount: Int,
  val tokensUsed: Int,
)

private data class PersonaOption(
  val id: String,
  val label: String,
  val prompt: String,
)

private val MURR_PERSONAS = listOf(
  PersonaOption("default", "Стандартный", ""),
  PersonaOption("coder", "Senior Кодер", "Ты Senior-разработчик и архитектор ПО. Отвечай на чистом русском языке, давай готовый рабочий код с краткими техническими пояснениями без лишней воды."),
  PersonaOption("strict", "Строгий", "Отвечай максимально кратко, чётко и структурно (списками и фактами) на чистом русском языке, без воды, шуток и лишних эмодзи."),
  PersonaOption("creative", "Креативный", "Ты креативный соавтор и сценарист. Предлагай яркие, нестандартные идеи, пиши живым, выразительным русским языком."),
  PersonaOption("unfiltered", "Без фильтров", "Отвечай прямо, честно и по существу на чистом русском языке, без нравоучений, формальных оговорок и лишних извинений."),
)

private fun encodeUriToJpegBase64(context: Context, uri: Uri, displayName: String, maxSide: Int = 1024): AttachedImage? {
  return try {
    val optsBounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, optsBounds) }
    val origW = optsBounds.outWidth
    val origH = optsBounds.outHeight
    if (origW <= 0 || origH <= 0) return null
    var sample = 1
    while (origW / sample > maxSide * 2 || origH / sample > maxSide * 2) {
      sample *= 2
    }
    val optsDecode = BitmapFactory.Options().apply { inSampleSize = sample }
    val decoded = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, optsDecode) }
      ?: return null
    val w = decoded.width
    val h = decoded.height
    val scaled = if (w > maxSide || h > maxSide) {
      val ratio = maxSide.toFloat() / maxOf(w, h).toFloat()
      val nw = (w * ratio).roundToInt().coerceAtLeast(1)
      val nh = (h * ratio).roundToInt().coerceAtLeast(1)
      Bitmap.createScaledBitmap(decoded, nw, nh, true).also {
        if (it !== decoded) decoded.recycle()
      }
    } else {
      decoded
    }
    val baos = ByteArrayOutputStream()
    scaled.compress(Bitmap.CompressFormat.JPEG, 82, baos)
    val b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP)
    AttachedImage(name = displayName, dataUri = "data:image/jpeg;base64,$b64", preview = scaled)
  } catch (_: Exception) {
    null
  }
}

private suspend fun fetchMyFeedback(
  serverAddr: String,
  authToken: String,
  markSeen: Boolean,
): Pair<Int, List<UserFeedbackItem>> = withContext(Dispatchers.IO) {
  if (authToken.isBlank() || serverAddr.isBlank()) return@withContext (0 to emptyList())
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val qs = if (markSeen) "?mark_seen=1" else ""
    val conn = (URL("$base/api/feedback/my$qs").openConnection() as HttpURLConnection).apply {
      requestMethod = "GET"
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("X-Murr-Auth", authToken)
    }
    val code = conn.responseCode
    val body = if (code in 200..299) conn.inputStream.bufferedReader(Charsets.UTF_8).readText() else ""
    conn.disconnect()
    if (code !in 200..299 || body.isBlank()) return@withContext (0 to emptyList())
    val obj = JSONObject(body)
    val unread = obj.optInt("unread_replies", 0)
    val arr = obj.optJSONArray("items") ?: JSONArray()
    val list = mutableListOf<UserFeedbackItem>()
    for (i in 0 until arr.length()) {
      val it = arr.optJSONObject(i) ?: continue
      list.add(
        UserFeedbackItem(
          id = it.optString("id", "fb_$i"),
          category = it.optString("category", "Отзыв"),
          message = it.optString("message", ""),
          timestamp = it.optString("timestamp", ""),
          adminReply = it.optString("admin_reply", ""),
          adminReplyAt = it.optString("admin_reply_at", ""),
        )
      )
    }
    unread to list
  } catch (_: Exception) {
    0 to emptyList()
  }
}

private suspend fun fetchApiKeys(
  serverAddr: String,
  authToken: String,
): Pair<String?, List<ApiKeyItem>> = withContext(Dispatchers.IO) {
  if (authToken.isBlank() || serverAddr.isBlank()) return@withContext ("Войдите в аккаунт" to emptyList())
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val conn = (URL("$base/api/keys").openConnection() as HttpURLConnection).apply {
      requestMethod = "GET"
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("X-Murr-Auth", authToken)
    }
    val code = conn.responseCode
    val body = (if (code in 200..299) conn.inputStream else conn.errorStream)
      ?.bufferedReader(Charsets.UTF_8)?.readText() ?: ""
    conn.disconnect()
    val obj = try { JSONObject(body) } catch (_: Exception) { JSONObject() }
    if (code !in 200..299) return@withContext (obj.optString("error", "HTTP $code") to emptyList())
    val arr = obj.optJSONArray("keys") ?: JSONArray()
    val list = mutableListOf<ApiKeyItem>()
    for (i in 0 until arr.length()) {
      val it = arr.optJSONObject(i) ?: continue
      list.add(
        ApiKeyItem(
          key = it.optString("key", ""),
          label = it.optString("label", "API Key"),
          requestsCount = it.optInt("requests_count", 0),
          tokensUsed = it.optInt("tokens_used", 0),
        )
      )
    }
    null to list
  } catch (e: Exception) {
    ("Нет связи: ${e.message ?: "таймаут"}" to emptyList())
  }
}

private suspend fun createApiKeyOnServer(
  serverAddr: String,
  authToken: String,
  label: String,
): Pair<Boolean, String> = withContext(Dispatchers.IO) {
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val payload = JSONObject().apply { put("label", label.ifBlank { "API Key" }) }.toString().toByteArray(Charsets.UTF_8)
    val conn = (URL("$base/api/keys/create").openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      doOutput = true
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("Content-Type", "application/json; charset=utf-8")
      setRequestProperty("X-Murr-Auth", authToken)
    }
    conn.outputStream.use { it.write(payload) }
    val code = conn.responseCode
    val body = (if (code in 200..299) conn.inputStream else conn.errorStream)
      ?.bufferedReader(Charsets.UTF_8)?.readText() ?: ""
    conn.disconnect()
    val obj = try { JSONObject(body) } catch (_: Exception) { JSONObject() }
    if (code in 200..299 && obj.optBoolean("ok", false)) true to "✓ Ключ создан!"
    else false to obj.optString("error", "Ошибка создания (HTTP $code)")
  } catch (e: Exception) {
    false to "Ошибка сети: ${e.message ?: "таймаут"}"
  }
}

private suspend fun deleteApiKeyOnServer(
  serverAddr: String,
  authToken: String,
  key: String,
): Boolean = withContext(Dispatchers.IO) {
  try {
    val base = RpcService.normalizeBaseUrl(serverAddr)
    val payload = JSONObject().apply { put("key", key) }.toString().toByteArray(Charsets.UTF_8)
    val conn = (URL("$base/api/keys/delete").openConnection() as HttpURLConnection).apply {
      requestMethod = "POST"
      doOutput = true
      connectTimeout = 4500
      readTimeout = 4500
      setRequestProperty("Content-Type", "application/json; charset=utf-8")
      setRequestProperty("X-Murr-Auth", authToken)
    }
    conn.outputStream.use { it.write(payload) }
    val code = conn.responseCode
    conn.disconnect()
    code in 200..299
  } catch (_: Exception) {
    false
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
  var uiStyle by remember { mutableStateOf(prefs.getString("ui_style", "liquid") ?: "liquid") }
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

  val palette = if (uiStyle == "liquid") {
    if (isDark) MurrLiquidDark else MurrLiquidLight
  } else {
    if (isDark) MurrDark else MurrLight
  }

  val setDarkTheme: (Boolean) -> Unit = { dark ->
    isDark = dark
    prefs.edit().putBoolean("is_dark_theme", dark).apply()
  }
  val setUiStyle: (String) -> Unit = { st ->
    val next = if (st == "classic") "classic" else "liquid"
    uiStyle = next
    prefs.edit().putString("ui_style", next).apply()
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
      Box(modifier = Modifier.fillMaxSize()) {
        if (palette.isLiquid) {
          LiquidWaveBackdrop(isDark = palette.isDark, modifier = Modifier.fillMaxSize())
        }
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
            uiStyle = uiStyle,
            onSetDarkTheme = setDarkTheme,
            onSetUiStyle = setUiStyle,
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
  uiStyle: String,
  onSetDarkTheme: (Boolean) -> Unit,
  onSetUiStyle: (String) -> Unit,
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
  var unreadReplies by remember { mutableStateOf(0) }
  var myFeedbackList by remember { mutableStateOf<List<UserFeedbackItem>>(emptyList()) }
  var fbLoadingMy by remember { mutableStateOf(false) }

  var settingsCheckStatus by remember { mutableStateOf<Pair<Boolean, String>?>(null) }
  var settingsChecking by remember { mutableStateOf(false) }
  var poolStats by remember { mutableStateOf<PoolStats?>(null) }
  val prefs = remember { context.getSharedPreferences("mesh_prefs", Context.MODE_PRIVATE) }
  var systemPrompt by remember { mutableStateOf(prefs.getString("system_prompt", "") ?: "") }
  var selectedPersonaId by remember { mutableStateOf("default") }
  var personaMenuExpanded by remember { mutableStateOf(false) }
  var webSearchEnabled by remember { mutableStateOf(false) }
  var thinkMode by remember { mutableStateOf("auto") }
  var chatSearchQuery by remember { mutableStateOf("") }
  var backupHosts by remember { mutableStateOf(prefs.getString("backup_hosts", "") ?: "") }
  var attachedFile by remember { mutableStateOf<Pair<String, String>?>(null) }
  var attachedImage by remember { mutableStateOf<AttachedImage?>(null) }
  var updateInfo by remember { mutableStateOf<Pair<String, String>?>(null) }

  // API keys management state
  var apiKeys by remember { mutableStateOf<List<ApiKeyItem>>(emptyList()) }
  var apiKeysErr by remember { mutableStateOf<String?>(null) }
  var apiKeysMsg by remember { mutableStateOf("") }
  var newKeyLabel by remember { mutableStateOf("") }
  var apiKeysLoading by remember { mutableStateOf(false) }

  // Android TTS for read-aloud
  var ttsReady by remember { mutableStateOf(false) }
  var speakingMsgIndex by remember { mutableStateOf(-1) }
  val ttsEngine = remember {
    var engine: TextToSpeech? = null
    engine = TextToSpeech(context.applicationContext) { status ->
      if (status == TextToSpeech.SUCCESS) {
        engine?.language = Locale("ru", "RU")
        ttsReady = true
      }
    }
    engine
  }
  DisposableEffect(Unit) {
    onDispose {
      try {
        ttsEngine.stop()
        ttsEngine.shutdown()
      } catch (_: Exception) {}
    }
  }

  // Android speech-to-text launcher
  val speechLauncher = rememberLauncherForActivityResult(
    contract = ActivityResultContracts.StartActivityForResult()
  ) { result ->
    if (result.resultCode == Activity.RESULT_OK) {
      val spoken = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.trim()
      if (!spoken.isNullOrEmpty()) {
        inputText = if (inputText.isBlank()) spoken else "${inputText.trimEnd()} $spoken"
      }
    }
  }

  val filePickerLauncher = rememberLauncherForActivityResult(
    contract = ActivityResultContracts.OpenDocument()
  ) { uri: Uri? ->
    if (uri != null) {
      scope.launch {
        try {
          var displayName = "file.txt"
          context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
              val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
              if (idx >= 0) displayName = c.getString(idx) ?: displayName
            }
          }
          val mime = context.contentResolver.getType(uri) ?: ""
          val lower = displayName.lowercase()
          val isImg = mime.startsWith("image/") || lower.endsWith(".jpg") || lower.endsWith(".jpeg") || lower.endsWith(".png") || lower.endsWith(".webp")
          if (isImg) {
            val encoded = withContext(Dispatchers.IO) { encodeUriToJpegBase64(context, uri, displayName, 1024) }
            if (encoded != null) {
              attachedImage = encoded
            }
          } else {
            val rawText = withContext(Dispatchers.IO) {
              context.contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { r ->
                val buf = CharArray(40000)
                val n = r.read(buf)
                if (n > 0) String(buf, 0, n) else ""
              } ?: ""
            }
            if (rawText.isNotBlank()) {
              attachedFile = displayName to rawText
            }
          }
        } catch (_: Exception) {}
      }
    }
  }

  // Check for APK updates (current versionCode is 3)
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
          val remoteCode = obj.optInt("android_version_code", 3)
          val remoteVer = obj.optString("android_version", "")
          val apkPath = obj.optString("apk_url", "/MeshWorker.apk")
          if (remoteCode > 3 && remoteVer.isNotBlank()) {
            withContext(Dispatchers.Main) {
              updateInfo = remoteVer to "$baseUrl$apkPath"
            }
          }
        }
        conn.disconnect()
      } catch (_: Exception) {}
    }
  }

  // Background check for unread developer replies to user's feedback
  LaunchedEffect(serverAddr, authToken) {
    if (serverAddr.isNotBlank() && authToken.isNotBlank()) {
      val (unread, list) = fetchMyFeedback(serverAddr, authToken, markSeen = false)
      unreadReplies = unread
      myFeedbackList = list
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

  LaunchedEffect(settingsProgress > 0.5f, serverAddr, authToken) {
    if (settingsProgress > 0.5f) {
      if (authToken.isNotBlank()) {
        apiKeysLoading = true
        val (err, keys) = fetchApiKeys(serverAddr, authToken)
        apiKeysErr = err
        apiKeys = keys
        apiKeysLoading = false
      }
      while (true) {
        val res = checkServerConnection(serverAddr)
        poolStats = if (res.ok) res.pool else null
        if (res.peers.isNotEmpty()) {
          val merged = (backupHosts.split(",").map { it.trim() }.filter { it.isNotEmpty() } + res.peers)
            .distinct().take(12).joinToString(", ")
          if (merged != backupHosts) {
            backupHosts = merged
            prefs.edit().putString("backup_hosts", merged).apply()
          }
        }
        delay(5000)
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

  fun resolveActiveSystemPrompt(): String {
    if (selectedPersonaId != "default") {
      val preset = MURR_PERSONAS.firstOrNull { it.id == selectedPersonaId }?.prompt ?: ""
      if (preset.isNotBlank()) return preset
    }
    return systemPrompt.trim()
  }

  fun sendMessage(text: String, historyOverride: List<ChatMsg>? = null) {
    val filePair = if (historyOverride == null) attachedFile else null
    val imgToSend = if (historyOverride == null) attachedImage else null
    var trimmed = text.trim()
    if ((trimmed.isEmpty() && filePair == null && imgToSend == null) || isGenerating) return
    if (filePair != null) {
      val ext = filePair.first.substringAfterLast('.', "").lowercase().filter { it.isLetterOrDigit() }
      val block = "📎 Файл: `${filePair.first}`\n```$ext\n${filePair.second}\n```"
      trimmed = if (trimmed.isNotEmpty()) "$trimmed\n\n$block" else block
      attachedFile = null
    }
    if (imgToSend != null) {
      attachedImage = null
    }
    if (historyOverride == null) {
      inputText = ""
    }

    val displayPrompt = trimmed.ifEmpty { "Что изображено на этом фото?" }
    val baseHistory = historyOverride ?: messages
    val userChatMsg = ChatMsg(
      role = "user",
      content = if (imgToSend != null) "$displayPrompt\n\n[📷 ${imgToSend.name}]" else displayPrompt,
      imageBase64 = imgToSend?.dataUri,
    )
    val withUser = baseHistory + userChatMsg
    messages = withUser + ChatMsg("assistant", "")
    isGenerating = true

    genJob = scope.launch {
      val t0 = System.nanoTime()
      var reply = ""
      var thinkingBuf = ""
      var thinkingActive = false
      var thinkT0 = 0L
      var thinkingSec = 0.0
      var statusNote = ""
      var sourcesList = emptyList<SearchSource>()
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
          val recentMsgs = withUser.takeLast(12)
          recentMsgs.forEachIndexed { idx, m ->
            val isLastImgMsg = idx == recentMsgs.lastIndex && imgToSend != null && m.role == "user"
            if (isLastImgMsg) {
              val parts = JSONArray().apply {
                put(JSONObject().apply {
                  put("type", "text")
                  put("text", displayPrompt)
                })
                put(JSONObject().apply {
                  put("type", "image_url")
                  put("image_url", JSONObject().apply { put("url", imgToSend!!.dataUri) })
                })
              }
              reqMsgs.put(JSONObject().apply {
                put("role", "user")
                put("content", parts)
              })
            } else {
              reqMsgs.put(JSONObject().apply {
                put("role", m.role)
                put("content", m.content)
              })
            }
          }
          val activeSys = resolveActiveSystemPrompt()
          val payload = JSONObject().apply {
            put("messages", reqMsgs)
            if (activeSys.isNotBlank()) put("system_prompt", activeSys)
            put("max_new_tokens", 1024)
            put("temperature", 0.6)
            put("top_p", 0.9)
            put("web_search", webSearchEnabled)
            put("think_mode", thinkMode)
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
            if (obj.has("queue") && reply.isEmpty() && !thinkingActive) {
              val qPos = obj.optInt("queue", 1)
              statusNote = "⏳ В очереди (позиция $qPos) — сейчас отвечаю другим пользователям..."
              val snap = statusNote
              val srcs = sourcesList
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", snap, sources = srcs)
              }
            }
            if (obj.has("status") && reply.isEmpty()) {
              statusNote = obj.optString("status", "")
              val snap = statusNote
              val srcs = sourcesList
              val th = thinkingBuf
              val thSec = thinkingSec
              val thAct = thinkingActive
              withContext(Dispatchers.Main) {
                if (snap.isNotBlank()) {
                  messages = withUser + ChatMsg("assistant", snap, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = thAct)
                }
              }
            }
            if (obj.has("sources")) {
              val sArr = obj.optJSONArray("sources")
              if (sArr != null && sArr.length() > 0) {
                val parsed = mutableListOf<SearchSource>()
                for (si in 0 until sArr.length()) {
                  val so = sArr.optJSONObject(si) ?: continue
                  parsed.add(SearchSource(so.optString("title", "Источник"), so.optString("url", "")))
                }
                sourcesList = parsed
                val curDisplay = reply.ifEmpty { statusNote }
                val srcs = sourcesList
                val th = thinkingBuf
                val thSec = thinkingSec
                val thAct = thinkingActive
                withContext(Dispatchers.Main) {
                  messages = withUser + ChatMsg("assistant", curDisplay, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = thAct)
                }
              }
            }
            if (obj.optBoolean("thinking_start", false)) {
              if (!thinkingActive) {
                thinkingActive = true
                if (thinkT0 == 0L) thinkT0 = System.nanoTime()
              }
              val cur = reply
              val srcs = sourcesList
              val th = thinkingBuf
              val thSec = ((System.nanoTime() - thinkT0) / 1e9).coerceAtLeast(0.1)
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", cur, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = true)
              }
            }
            if (obj.has("thinking")) {
              if (!thinkingActive) {
                thinkingActive = true
                if (thinkT0 == 0L) thinkT0 = System.nanoTime()
              }
              thinkingBuf += obj.optString("thinking", "")
              thinkingSec = ((System.nanoTime() - thinkT0) / 1e9).coerceAtLeast(0.1)
              val cur = reply
              val srcs = sourcesList
              val th = thinkingBuf
              val thSec = thinkingSec
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", cur, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = true)
              }
            }
            if (obj.optBoolean("thinking_done", false)) {
              thinkingActive = false
              thinkingSec = obj.optDouble("thinking_sec", if (thinkT0 > 0L) (System.nanoTime() - thinkT0) / 1e9 else 0.1).coerceAtLeast(0.1)
              val cur = reply
              val srcs = sourcesList
              val th = thinkingBuf
              val thSec = thinkingSec
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", cur, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = false)
              }
            }
            if (obj.has("token")) {
              if (thinkingActive) {
                thinkingActive = false
                thinkingSec = if (thinkT0 > 0L) ((System.nanoTime() - thinkT0) / 1e9).coerceAtLeast(0.1) else 0.1
              }
              chunks += 1
              reply += obj.getString("token")
              val cur = reply
              val srcs = sourcesList
              val th = thinkingBuf
              val thSec = thinkingSec
              withContext(Dispatchers.Main) {
                messages = withUser + ChatMsg("assistant", cur, sources = srcs, thinking = th, thinkingSec = thSec, isThinking = false)
              }
            }
            if (obj.optBoolean("done", false)) {
              if (thinkingActive) {
                thinkingActive = false
                thinkingSec = if (thinkT0 > 0L) ((System.nanoTime() - thinkT0) / 1e9).coerceAtLeast(0.1) else 0.1
              }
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
        if (thinkingActive) {
          thinkingActive = false
          thinkingSec = if (thinkT0 > 0L) ((System.nanoTime() - thinkT0) / 1e9).coerceAtLeast(0.1) else 0.1
        }
        val finalMsgs = withUser + ChatMsg("assistant", reply.trim(), meta, sources = sourcesList, thinking = thinkingBuf.trim(), thinkingSec = thinkingSec, isThinking = false)
        messages = finalMsgs
        persistCurrent(finalMsgs)
        isGenerating = false
      }
    }
  }

  fun regenerateLast() {
    if (isGenerating || messages.size < 2) return
    val withoutLastAst = if (messages.lastOrNull()?.role == "assistant") messages.dropLast(1) else messages
    val lastUser = withoutLastAst.lastOrNull() ?: return
    if (lastUser.role != "user") return
    val priorHistory = withoutLastAst.dropLast(1)
    sendMessage(lastUser.content, historyOverride = priorHistory)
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
        drawerContainerColor = if (p.isLiquid) Color(if (p.isDark) 0xF20D2019 else 0xF5F4FAF6) else p.elevated,
        modifier = Modifier.width(300.dp)
      ) {
        Column(
          modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(16.dp),
          verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
          Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
          ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
              MurrCatLogo(size = 26.dp, accent = p.accent, eyeColor = p.bg)
              Text("murr AI", fontSize = 17.sp, fontWeight = FontWeight.Bold, color = p.text)
            }
            Button(
              onClick = {
                startNewChat()
                scope.launch { drawerState.close() }
              },
              contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
              colors = ButtonDefaults.buttonColors(containerColor = p.ctaBg, contentColor = p.ctaFg),
              shape = RoundedCornerShape(10.dp)
            ) {
              Text("+ Новый чат", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = p.ctaFg)
            }
          }

          OutlinedTextField(
            value = chatSearchQuery,
            onValueChange = { chatSearchQuery = it },
            placeholder = { Text("Поиск по чатам...", fontSize = 13.sp, color = p.muted) },
            singleLine = true,
            shape = RoundedCornerShape(12.dp),
            textStyle = LocalTextStyle.current.copy(fontSize = 13.sp, color = p.text),
            colors = OutlinedTextFieldDefaults.colors(
              focusedContainerColor = p.surface,
              unfocusedContainerColor = p.surface,
              focusedBorderColor = p.accent,
              unfocusedBorderColor = p.border,
            ),
            modifier = Modifier.fillMaxWidth()
          )

          Text("НЕДАВНИЕ", fontSize = 10.5.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.8.sp, color = p.muted)

          val filteredChats = remember(savedChats, chatSearchQuery) {
            val q = chatSearchQuery.trim().lowercase()
            if (q.isEmpty()) savedChats
            else savedChats.filter { c ->
              c.title.lowercase().contains(q) || c.messages.any { it.content.lowercase().contains(q) }
            }
          }

          LazyColumn(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(4.dp)
          ) {
            if (filteredChats.isEmpty()) {
              item {
                Text(
                  if (savedChats.isEmpty()) "История пока пуста. Все чаты хранятся локально на этом телефоне." else "Ничего не найдено.",
                  fontSize = 13.sp,
                  color = p.muted,
                  modifier = Modifier.padding(vertical = 8.dp)
                )
              }
            } else {
              items(filteredChats, key = { it.id }) { chat ->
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
                    color = if (active) p.accentText else p.text,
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
              scope.launch {
                fbLoadingMy = true
                val (unread, list) = fetchMyFeedback(serverAddr, authToken, markSeen = true)
                unreadReplies = unread
                myFeedbackList = list
                fbLoadingMy = false
              }
            },
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier.fillMaxWidth()
          ) {
            Row(
              verticalAlignment = Alignment.CenterVertically,
              horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
              Text("✉ Обратная связь", fontSize = 13.sp, color = p.text)
              if (unreadReplies > 0) {
                Box(
                  modifier = Modifier
                    .size(8.dp)
                    .clip(CircleShape)
                    .background(p.accentText)
                )
              }
            }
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
        containerColor = if (p.isLiquid) Color(if (p.isDark) 0xFF122820 else 0xFFF5FBF7) else p.elevated,
        title = { Text("Обратная связь", color = p.text, fontWeight = FontWeight.Bold) },
        text = {
          Column(
            modifier = Modifier.verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp)
          ) {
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
              minLines = 2,
              maxLines = 4,
              modifier = Modifier.fillMaxWidth()
            )
            fbStatus?.let { (ok, msg) ->
              Text(msg, fontSize = 12.sp, color = if (ok) p.accentText else p.danger)
            }
            if (fbLoadingMy) {
              Text("Загрузка моих обращений...", fontSize = 11.5.sp, color = p.muted)
            } else if (myFeedbackList.isNotEmpty()) {
              HorizontalDivider(color = p.border)
              Text("Мои обращения и ответы", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
              Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                myFeedbackList.forEach { item ->
                  Column(
                    modifier = Modifier
                      .fillMaxWidth()
                      .clip(RoundedCornerShape(10.dp))
                      .background(p.surface)
                      .border(1.dp, p.border, RoundedCornerShape(10.dp))
                      .padding(10.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                  ) {
                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                      Text(item.category, fontSize = 11.sp, color = p.muted)
                      Text(item.timestamp, fontSize = 11.sp, color = p.muted)
                    }
                    Text(item.message, fontSize = 12.5.sp, color = p.text)
                    if (item.adminReply.isNotBlank()) {
                      Column(
                        modifier = Modifier
                          .fillMaxWidth()
                          .clip(RoundedCornerShape(8.dp))
                          .background(p.accentSoft)
                          .border(1.dp, p.accent, RoundedCornerShape(8.dp))
                          .padding(8.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp)
                      ) {
                        Text(
                          "👑 Ответ разработчика · ${item.adminReplyAt}",
                          fontSize = 11.sp,
                          fontWeight = FontWeight.SemiBold,
                          color = p.accentText
                        )
                        Text(item.adminReply, fontSize = 12.5.sp, color = p.text)
                      }
                    } else {
                      Text("Ожидает ответа...", fontSize = 11.sp, color = p.muted)
                    }
                  }
                }
              }
            }
          }
        },
        confirmButton = {
          Button(
            enabled = !fbSending,
            colors = ButtonDefaults.buttonColors(containerColor = p.ctaBg, contentColor = p.ctaFg),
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
                  val (_, list) = fetchMyFeedback(serverAddr, authToken, markSeen = true)
                  myFeedbackList = list
                }
              }
            }
          ) {
            Text(if (fbSending) "Отправка..." else "Отправить", color = p.ctaFg)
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
        .background(if (p.isLiquid) Color.Transparent else p.bg)
    ) {
      val widthPx = with(LocalDensity.current) { maxWidth.toPx() }.coerceAtLeast(1f)

      Column(
        modifier = Modifier
          .fillMaxSize()
          .windowInsetsPadding(WindowInsets.systemBars)
      ) {
        // Mobile top bar: circular ☰ (left) + centered murr [AI] + circular new-chat ✎ + morphing ⚙/→ spacer (right)
        Row(
          modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
          verticalAlignment = Alignment.CenterVertically,
          horizontalArrangement = Arrangement.SpaceBetween
        ) {
          Box(
            modifier = Modifier
              .size(38.dp)
              .clip(CircleShape)
              .background(p.elevated)
              .border(1.dp, p.border, CircleShape)
              .clickable { scope.launch { drawerState.open() } },
            contentAlignment = Alignment.Center
          ) {
            VectorMenuIcon(color = p.text, size = 18.dp)
          }

          Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp)
          ) {
            MurrCatLogo(size = 24.dp, accent = p.accent, eyeColor = if (p.isDark) Color(0xFF0B1C15) else Color.White)
            Text("murr", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = p.text, letterSpacing = (-0.3).sp)
            Box(
              modifier = Modifier
                .clip(RoundedCornerShape(7.dp))
                .background(p.accentSoft)
                .border(1.dp, p.border, RoundedCornerShape(7.dp))
                .padding(horizontal = 6.dp, vertical = 2.dp)
            ) {
              Text("AI", fontSize = 10.sp, fontWeight = FontWeight.Bold, color = p.accentText)
            }
          }

          Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
          ) {
            Box(
              modifier = Modifier
                .alpha((1f - settingsProgress * 2.2f).coerceIn(0f, 1f))
                .size(36.dp)
                .clip(CircleShape)
                .background(p.elevated)
                .border(1.dp, p.border, CircleShape)
                .clickable(enabled = settingsProgress < 0.2f) { startNewChat() },
              contentAlignment = Alignment.Center
            ) {
              VectorEditIcon(color = p.text, size = 16.dp)
            }
            Spacer(modifier = Modifier.size(38.dp))
          }
        }

        // Figma-style Persona selector capsule (default "Стандартный" with no model picker)
        val activePersona = MURR_PERSONAS.firstOrNull { it.id == selectedPersonaId } ?: MURR_PERSONAS.first()
        Row(
          modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp)
            .padding(bottom = 4.dp),
          horizontalArrangement = Arrangement.SpaceBetween,
          verticalAlignment = Alignment.CenterVertically
        ) {
          Box {
            Row(
              modifier = Modifier
                .clip(RoundedCornerShape(999.dp))
                .background(p.elevated)
                .border(1.dp, p.border, RoundedCornerShape(999.dp))
                .clickable { personaMenuExpanded = true }
                .padding(horizontal = 13.dp, vertical = 7.dp),
              verticalAlignment = Alignment.CenterVertically,
              horizontalArrangement = Arrangement.spacedBy(7.dp)
            ) {
              VectorStarIcon(color = p.accentText, size = 14.dp)
              Text(activePersona.label, fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
              VectorChevronDownIcon(color = p.muted, size = 13.dp)
            }
            DropdownMenu(
              expanded = personaMenuExpanded,
              onDismissRequest = { personaMenuExpanded = false },
              modifier = Modifier.background(if (p.isLiquid) Color(if (p.isDark) 0xFF11261E else 0xFFF7FBF8) else p.elevated)
            ) {
              MURR_PERSONAS.forEach { opt ->
                val isSel = opt.id == selectedPersonaId
                DropdownMenuItem(
                  text = {
                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      horizontalArrangement = Arrangement.SpaceBetween,
                      verticalAlignment = Alignment.CenterVertically
                    ) {
                      Text(
                        opt.label,
                        fontSize = 13.5.sp,
                        fontWeight = if (isSel) FontWeight.SemiBold else FontWeight.Normal,
                        color = if (isSel) p.accentText else p.text
                      )
                      if (isSel) Text("  ✓", fontSize = 13.sp, color = p.accentText)
                    }
                  },
                  onClick = {
                    selectedPersonaId = opt.id
                    personaMenuExpanded = false
                  }
                )
              }
            }
          }
          if (currentChatId != null && messages.isNotEmpty()) {
            Text(
              "Чат · ${messages.size} сообщ.",
              fontSize = 11.5.sp,
              color = p.muted,
              maxLines = 1,
              overflow = TextOverflow.Ellipsis
            )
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
              // Deep Emerald Figma Hero Card
              Row(
                modifier = Modifier
                  .fillMaxWidth()
                  .clip(RoundedCornerShape(24.dp))
                  .background(
                    Brush.linearGradient(
                      listOf(Color(0xFF113327), Color(0xFF1A4636), Color(0xFF225744))
                    )
                  )
                  .border(1.dp, Color(0x30B5D9BF), RoundedCornerShape(24.dp))
                  .padding(horizontal = 20.dp, vertical = 20.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
              ) {
                Column(
                  modifier = Modifier.weight(1f),
                  verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                  Row(
                    modifier = Modifier
                      .clip(RoundedCornerShape(999.dp))
                      .background(Color(0x18FFFFFF))
                      .border(1.dp, Color(0x2EB5D9BF), RoundedCornerShape(999.dp))
                      .padding(horizontal = 10.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                  ) {
                    Box(modifier = Modifier.size(6.dp).clip(CircleShape).background(Color(0xFF8CE0B8)))
                    Text(
                      "ВАШ ИИ-АССИСТЕНТ",
                      fontSize = 9.5.sp,
                      fontWeight = FontWeight.SemiBold,
                      letterSpacing = 0.7.sp,
                      color = Color(0xFFCBE8D4)
                    )
                  }
                  Text(
                    "Привет, я Murr.",
                    fontSize = 25.sp,
                    fontWeight = FontWeight.Bold,
                    lineHeight = 29.sp,
                    color = Color.White
                  )
                  Text(
                    "Помогу придумать, разобраться и сделать.",
                    fontSize = 13.sp,
                    lineHeight = 18.sp,
                    color = Color(0xCCF2F7F4)
                  )
                }
                Spacer(modifier = Modifier.width(12.dp))
                MurrCatLogo(size = 76.dp, accent = Color(0xFF84CFC0), eyeColor = Color(0xFF163B2E))
              }

              Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
              ) {
                Text(
                  "С чего начнём?",
                  fontSize = 16.sp,
                  fontWeight = FontWeight.SemiBold,
                  color = p.text
                )
                Text(
                  "4 ИДЕИ",
                  fontSize = 10.5.sp,
                  fontWeight = FontWeight.SemiBold,
                  letterSpacing = 0.8.sp,
                  color = p.muted
                )
              }

              Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                  StarterCard(
                    p = p,
                    icon = "💡",
                    title = "Придумать идеи",
                    sub = "Подарок, проект, отдых",
                    modifier = Modifier.weight(1f),
                    onClick = { sendMessage("Подкинь 5 свежих и нестандартных идей для проекта, подарка или выходных") }
                  )
                  StarterCard(
                    p = p,
                    icon = "✎",
                    title = "Написать текст",
                    sub = "Письмо, пост, черновик",
                    modifier = Modifier.weight(1f),
                    onClick = { sendMessage("Помоги написать живой, понятный текст, письмо или пост") }
                  )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                  StarterCard(
                    p = p,
                    icon = "📖",
                    title = "Разобраться",
                    sub = "Просто о сложном",
                    modifier = Modifier.weight(1f),
                    onClick = { sendMessage("Объясни простыми словами, как устроены современные нейросети") }
                  )
                  StarterCard(
                    p = p,
                    icon = "🗓",
                    title = "Составить план",
                    sub = "Чёткие шаги к цели",
                    modifier = Modifier.weight(1f),
                    onClick = { sendMessage("Помоги составить пошаговый план на неделю, чтобы всё успеть и не выгореть") }
                  )
                }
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
          itemsIndexed(messages) { msgIdx, msg ->
            val isUser = msg.role == "user"
            if (isUser) {
              Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                Column(
                  modifier = Modifier
                    .widthIn(max = 305.dp)
                    .clip(RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                    .background(p.userBubble)
                    .border(1.dp, p.border, RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                    .padding(horizontal = 14.dp, vertical = 11.dp),
                  verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                  val decodedBmp = remember(msg.imageBase64) {
                    val b64 = msg.imageBase64
                    if (b64.isNullOrBlank()) null
                    else try {
                      val clean = b64.substringAfter("base64,", b64)
                      val bytes = Base64.decode(clean, Base64.DEFAULT)
                      BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    } catch (_: Exception) { null }
                  }
                  decodedBmp?.let { bmp ->
                    Image(
                      bitmap = bmp.asImageBitmap(),
                      contentDescription = "Фото",
                      contentScale = ContentScale.Crop,
                      modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 180.dp)
                        .clip(RoundedCornerShape(10.dp))
                    )
                  }
                  SelectionContainer {
                    Text(msg.content, fontSize = 14.5.sp, lineHeight = 20.sp, color = p.userText)
                  }
                }
              }
            } else {
              var copied by remember(msg.content) { mutableStateOf(false) }
              val isSpeakingThis = speakingMsgIndex == msgIdx
              Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                  MurrCatLogo(size = 18.dp, accent = p.accent, eyeColor = p.bg)
                  Text("murr AI", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  Text("· На вашей стороне", fontSize = 12.sp, color = p.muted)
                }
                if (msg.sources.isNotEmpty()) {
                  Column(
                    modifier = Modifier
                      .fillMaxWidth()
                      .clip(RoundedCornerShape(12.dp))
                      .background(p.elevated)
                      .border(1.dp, p.border, RoundedCornerShape(12.dp))
                      .padding(10.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                  ) {
                    Text(
                      "🔎 Поиск в интернете · ${msg.sources.size} ресурс.",
                      fontSize = 11.5.sp,
                      fontWeight = FontWeight.SemiBold,
                      color = p.accentText
                    )
                    Row(
                      modifier = Modifier.horizontalScroll(rememberScrollState()),
                      horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                      msg.sources.forEach { src ->
                        val host = try {
                          URL(src.url).host.removePrefix("www.")
                        } catch (_: Exception) { "" }
                        Row(
                          modifier = Modifier
                            .clip(RoundedCornerShape(9.dp))
                            .background(p.surface)
                            .border(1.dp, p.border, RoundedCornerShape(9.dp))
                            .clickable(enabled = src.url.isNotBlank()) {
                              try {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(src.url)))
                              } catch (_: Exception) {}
                            }
                            .padding(horizontal = 9.dp, vertical = 5.dp),
                          verticalAlignment = Alignment.CenterVertically
                        ) {
                          Text(
                            text = if (host.isNotEmpty()) "🌐 $host · ${src.title.take(30)}" else "🌐 ${src.title.take(36)}",
                            fontSize = 11.sp,
                            color = p.text,
                            maxLines = 1
                          )
                        }
                      }
                    }
                  }
                }
                if (msg.isThinking || msg.thinking.isNotEmpty()) {
                  var thinkExpanded by remember(msgIdx) { mutableStateOf(false) }
                  Column(
                    modifier = Modifier
                      .fillMaxWidth()
                      .clip(RoundedCornerShape(12.dp))
                      .background(p.elevated)
                      .border(1.dp, if (msg.isThinking) p.accent.copy(alpha = 0.55f) else p.border, RoundedCornerShape(12.dp))
                      .clickable { thinkExpanded = !thinkExpanded }
                      .padding(horizontal = 11.dp, vertical = 9.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                  ) {
                    Row(
                      modifier = Modifier.fillMaxWidth(),
                      verticalAlignment = Alignment.CenterVertically,
                      horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                      Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(7.dp)
                      ) {
                        Box(
                          modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(p.accent)
                        )
                        Text(
                          text = if (msg.isThinking) {
                            String.format("Думаю... %.1f с", msg.thinkingSec.coerceAtLeast(0.1))
                          } else {
                            String.format("Размышляла %.1f с", msg.thinkingSec.coerceAtLeast(0.1))
                          },
                          fontSize = 12.sp,
                          fontWeight = FontWeight.SemiBold,
                          color = p.accentText
                        )
                      }
                      Text(
                        text = if (thinkExpanded) "Скрыть ▴" else "Показать ▾",
                        fontSize = 11.sp,
                        color = p.muted
                      )
                    }
                    if (thinkExpanded) {
                      HorizontalDivider(color = p.border)
                      Text(
                        text = msg.thinking.ifBlank { "Анализирую задачу..." },
                        fontSize = 12.sp,
                        lineHeight = 17.sp,
                        color = p.muted
                      )
                    }
                  }
                }
                if (msg.content.isNotEmpty() || !msg.isThinking) {
                  SelectionContainer {
                    Text(
                      text = msg.content.ifEmpty { "..." },
                      fontSize = 14.5.sp,
                      lineHeight = 21.sp,
                      color = p.text
                    )
                  }
                }
                if (msg.content.isNotEmpty()) {
                  HorizontalDivider(color = p.border)
                  Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                  ) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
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
                          .padding(horizontal = 9.dp, vertical = 5.dp)
                      ) {
                        Text(
                          text = if (copied) "✓ Скопировано" else "⧉ Копир.",
                          fontSize = 11.5.sp,
                          color = if (copied) p.accentText else p.muted
                        )
                      }
                      if (ttsReady) {
                        Box(
                          modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .background(if (isSpeakingThis) p.accentSoft else p.elevated)
                            .border(1.dp, if (isSpeakingThis) p.accent else p.border, RoundedCornerShape(8.dp))
                            .clickable {
                              if (isSpeakingThis) {
                                ttsEngine.stop()
                                speakingMsgIndex = -1
                              } else {
                                val cleanSpeech = msg.content.replace(Regex("```[\\s\\S]*?```"), " фрагмент кода ").replace(Regex("[*_`#>]"), " ").trim()
                                ttsEngine.speak(cleanSpeech.take(3500), TextToSpeech.QUEUE_FLUSH, null, "murr_$msgIdx")
                                speakingMsgIndex = msgIdx
                              }
                            }
                            .padding(horizontal = 9.dp, vertical = 5.dp)
                        ) {
                          Text(
                            text = if (isSpeakingThis) "⏹ Стоп" else "🔊",
                            fontSize = 11.5.sp,
                            color = if (isSpeakingThis) p.accentText else p.muted
                          )
                        }
                      }
                      if (msgIdx == messages.lastIndex && !isGenerating) {
                        Box(
                          modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .background(p.elevated)
                            .border(1.dp, p.border, RoundedCornerShape(8.dp))
                            .clickable { regenerateLast() }
                            .padding(horizontal = 9.dp, vertical = 5.dp)
                        ) {
                          Text("🔄 Заново", fontSize = 11.5.sp, color = p.muted)
                        }
                      }
                    }
                    if (msg.meta.isNotEmpty()) {
                      Text(msg.meta, fontSize = 10.5.sp, color = p.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                  }
                }
              }
            }
          }
        }
      }

      // Bottom two-tier glass composer card (Figma Murr style)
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
        if (attachedFile != null || attachedImage != null) {
          Row(
            modifier = Modifier
              .fillMaxWidth()
              .padding(bottom = 6.dp)
              .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically
          ) {
            attachedImage?.let { img ->
              Row(
                modifier = Modifier
                  .clip(RoundedCornerShape(12.dp))
                  .background(p.elevated)
                  .border(1.dp, p.border, RoundedCornerShape(12.dp))
                  .padding(4.dp, 4.dp, 10.dp, 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
              ) {
                img.preview?.let { bmp ->
                  Image(
                    bitmap = bmp.asImageBitmap(),
                    contentDescription = img.name,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.size(28.dp).clip(RoundedCornerShape(7.dp))
                  )
                }
                Text(img.name, fontSize = 12.sp, color = p.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                  "✕",
                  fontSize = 12.sp,
                  color = p.muted,
                  modifier = Modifier.clickable { attachedImage = null }.padding(horizontal = 2.dp)
                )
              }
            }
            attachedFile?.let { (fname, fcontent) ->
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
        }
        Column(
          modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(22.dp))
            .background(p.elevated)
            .border(1.dp, p.border, RoundedCornerShape(22.dp))
            .padding(start = 12.dp, end = 12.dp, top = 6.dp, bottom = 10.dp),
          verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
          OutlinedTextField(
            value = inputText,
            onValueChange = { inputText = it },
            placeholder = { Text("Спросите что угодно...", color = p.muted, fontSize = 14.5.sp) },
            maxLines = 4,
            colors = OutlinedTextFieldDefaults.colors(
              focusedBorderColor = Color.Transparent,
              unfocusedBorderColor = Color.Transparent,
              focusedContainerColor = Color.Transparent,
              unfocusedContainerColor = Color.Transparent,
              focusedTextColor = p.text,
              unfocusedTextColor = p.text,
            ),
            modifier = Modifier.fillMaxWidth()
          )
          Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
          ) {
            Row(
              modifier = Modifier.weight(1f).horizontalScroll(rememberScrollState()).padding(end = 8.dp),
              horizontalArrangement = Arrangement.spacedBy(7.dp),
              verticalAlignment = Alignment.CenterVertically
            ) {
              // Vector paperclip circle button
              Box(
                modifier = Modifier
                  .size(36.dp)
                  .clip(CircleShape)
                  .background(p.surface)
                  .border(1.dp, p.border, CircleShape)
                  .clickable { filePickerLauncher.launch(arrayOf("image/*", "text/*", "application/json", "application/xml", "*/*")) },
                contentAlignment = Alignment.Center
              ) {
                VectorPaperclipIcon(color = p.text, size = 17.dp)
              }
              // Text capsule web-search toggle: Поиск: Авто / Поиск: Вкл
              Row(
                modifier = Modifier
                  .height(36.dp)
                  .clip(RoundedCornerShape(999.dp))
                  .background(if (webSearchEnabled) p.accentSoft else p.surface)
                  .border(1.dp, if (webSearchEnabled) p.accent else p.border, RoundedCornerShape(999.dp))
                  .clickable { webSearchEnabled = !webSearchEnabled }
                  .padding(horizontal = 11.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp)
              ) {
                VectorGlobeIcon(color = if (webSearchEnabled) p.accentText else p.muted, size = 14.dp)
                Text(
                  text = if (webSearchEnabled) "Поиск: Вкл" else "Поиск: Авто",
                  fontSize = 11.5.sp,
                  fontWeight = if (webSearchEnabled) FontWeight.SemiBold else FontWeight.Medium,
                  color = if (webSearchEnabled) p.accentText else p.muted,
                  maxLines = 1
                )
              }
              // Thinking mode toggle: Думать: Авто / Вкл / Выкл
              val thinkOn = thinkMode == "on"
              val thinkOff = thinkMode == "off"
              Row(
                modifier = Modifier
                  .height(36.dp)
                  .clip(RoundedCornerShape(999.dp))
                  .background(if (thinkOn) p.accentSoft else p.surface)
                  .border(1.dp, if (thinkOn) p.accent else p.border, RoundedCornerShape(999.dp))
                  .clickable {
                    thinkMode = when (thinkMode) {
                      "auto" -> "on"
                      "on" -> "off"
                      else -> "auto"
                    }
                  }
                  .padding(horizontal = 11.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp)
              ) {
                VectorBulbIcon(
                  color = if (thinkOn) p.accentText else if (thinkOff) p.muted.copy(alpha = 0.55f) else p.muted,
                  size = 14.dp
                )
                Text(
                  text = when (thinkMode) {
                    "on" -> "Думать: Вкл"
                    "off" -> "Думать: Выкл"
                    else -> "Думать: Авто"
                  },
                  fontSize = 11.5.sp,
                  fontWeight = if (thinkOn) FontWeight.SemiBold else FontWeight.Medium,
                  color = if (thinkOn) p.accentText else if (thinkOff) p.muted.copy(alpha = 0.6f) else p.muted,
                  maxLines = 1
                )
              }
            }
            Row(
              horizontalArrangement = Arrangement.spacedBy(8.dp),
              verticalAlignment = Alignment.CenterVertically
            ) {
              // Vector mic button
              Box(
                modifier = Modifier
                  .size(36.dp)
                  .clip(CircleShape)
                  .background(p.surface)
                  .border(1.dp, p.border, CircleShape)
                  .clickable {
                    try {
                      val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU")
                        putExtra(RecognizerIntent.EXTRA_PROMPT, "Говорите...")
                      }
                      speechLauncher.launch(intent)
                    } catch (_: Exception) {}
                  },
                contentAlignment = Alignment.Center
              ) {
                VectorMicIcon(color = p.text, size = 16.dp)
              }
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
                    .background(p.ctaBg)
                    .clickable { sendMessage(inputText) },
                  contentAlignment = Alignment.Center
                ) {
                  VectorArrowUpIcon(color = p.ctaFg, size = 17.dp)
                }
              }
            }
          }
        }
        Spacer(modifier = Modifier.height(5.dp))
        Text(
          "Murr может ошибаться. Проверяйте важное.",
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
            .background(if (p.isLiquid) Color(if (p.isDark) 0xFA0C1D16 else 0xFAEAF3EC) else p.bg)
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
            // Theme & Liquid Glass UI style card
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
                      containerColor = if (!p.isDark) p.ctaBg else p.surface,
                      contentColor = if (!p.isDark) p.ctaFg else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Светлая", fontSize = 13.sp) }
                  Button(
                    onClick = { onSetDarkTheme(true) },
                    colors = ButtonDefaults.buttonColors(
                      containerColor = if (p.isDark) p.ctaBg else p.surface,
                      contentColor = if (p.isDark) p.ctaFg else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Тёмная", fontSize = 13.sp) }
                }

                Text("Стиль интерфейса", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                  Button(
                    onClick = { onSetUiStyle("liquid") },
                    colors = ButtonDefaults.buttonColors(
                      containerColor = if (uiStyle == "liquid") p.ctaBg else p.surface,
                      contentColor = if (uiStyle == "liquid") p.ctaFg else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("✨ Liquid Glass", fontSize = 12.5.sp) }
                  Button(
                    onClick = { onSetUiStyle("classic") },
                    colors = ButtonDefaults.buttonColors(
                      containerColor = if (uiStyle == "classic") p.ctaBg else p.surface,
                      contentColor = if (uiStyle == "classic") p.ctaFg else p.muted
                    ),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Классический", fontSize = 12.5.sp) }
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
                    text = if (poolStats != null) {
                      val g = poolStats!!.hostGpu
                      if (g.isNotBlank()) "Узлов онлайн: ${poolStats!!.nodesOnline} · $g"
                      else "Узлов онлайн: ${poolStats!!.nodesOnline}"
                    } else "Нет связи с хостом",
                    fontSize = 11.5.sp,
                    color = p.muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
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

            // OpenAI-compatible API keys management card
            Card(
              colors = CardDefaults.cardColors(containerColor = p.elevated),
              shape = RoundedCornerShape(16.dp),
              modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, p.border, RoundedCornerShape(16.dp))
            ) {
              Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Row(
                  modifier = Modifier.fillMaxWidth(),
                  horizontalArrangement = Arrangement.SpaceBetween,
                  verticalAlignment = Alignment.CenterVertically
                ) {
                  Text("🔑 OpenAI-совместимый API", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text)
                  Text("${apiKeys.size} / 5", fontSize = 11.5.sp, color = p.muted)
                }
                Text(
                  "Подключайте murr AI в Cursor, Cline, ботах и Python через /v1/chat/completions.",
                  fontSize = 12.sp,
                  color = p.muted
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                  OutlinedTextField(
                    value = newKeyLabel,
                    onValueChange = { newKeyLabel = it },
                    placeholder = { Text("Название ключа (напр. Bot)", fontSize = 12.sp) },
                    singleLine = true,
                    shape = RoundedCornerShape(11.dp),
                    textStyle = LocalTextStyle.current.copy(fontSize = 12.5.sp),
                    modifier = Modifier.weight(1f)
                  )
                  Button(
                    enabled = !apiKeysLoading,
                    onClick = {
                      scope.launch {
                        apiKeysLoading = true
                        val (ok, msg) = createApiKeyOnServer(serverAddr, authToken, newKeyLabel.trim())
                        apiKeysMsg = msg
                        if (ok) {
                          newKeyLabel = ""
                          val (err, keys) = fetchApiKeys(serverAddr, authToken)
                          apiKeysErr = err
                          apiKeys = keys
                        }
                        apiKeysLoading = false
                      }
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = p.ctaBg, contentColor = p.ctaFg),
                    shape = RoundedCornerShape(11.dp),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp)
                  ) { Text("+ Создать", fontSize = 12.sp) }
                }
                if (apiKeysMsg.isNotBlank()) {
                  Text(apiKeysMsg, fontSize = 11.5.sp, color = p.accentText)
                }
                apiKeysErr?.let { err ->
                  Text(err, fontSize = 11.5.sp, color = p.danger)
                }
                apiKeys.forEach { k ->
                  Row(
                    modifier = Modifier
                      .fillMaxWidth()
                      .clip(RoundedCornerShape(10.dp))
                      .background(p.surface)
                      .border(1.dp, p.border, RoundedCornerShape(10.dp))
                      .padding(horizontal = 10.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                  ) {
                    Column(modifier = Modifier.weight(1f)) {
                      Text(
                        "${k.label} · ${k.requestsCount} запр. · ${k.tokensUsed} ток.",
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = p.text
                      )
                      Text(
                        k.key,
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Monospace,
                        color = p.accentText,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                      )
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                      Text(
                        "Копир.",
                        fontSize = 11.5.sp,
                        color = p.accentText,
                        modifier = Modifier
                          .clip(RoundedCornerShape(6.dp))
                          .clickable {
                            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                            cm.setPrimaryClip(ClipData.newPlainText("murr_api_key", k.key))
                            apiKeysMsg = "✓ Ключ скопирован"
                          }
                          .padding(4.dp)
                      )
                      Text(
                        "✕",
                        fontSize = 12.sp,
                        color = p.danger,
                        modifier = Modifier
                          .clickable {
                            scope.launch {
                              deleteApiKeyOnServer(serverAddr, authToken, k.key)
                              val (err, keys) = fetchApiKeys(serverAddr, authToken)
                              apiKeysErr = err
                              apiKeys = keys
                            }
                          }
                          .padding(4.dp)
                      )
                    }
                  }
                }
                val baseV1 = RpcService.normalizeBaseUrl(serverAddr).trimEnd('/') + "/v1"
                val sampleK = apiKeys.firstOrNull()?.key ?: "murr_sk_ваш_ключ"
                SelectionContainer {
                  Text(
                    "base_url=\"$baseV1\"\napi_key=\"$sampleK\"\nmodel=\"murr-ai\"",
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    color = p.muted,
                    modifier = Modifier
                      .fillMaxWidth()
                      .clip(RoundedCornerShape(8.dp))
                      .background(p.surface)
                      .padding(8.dp)
                  )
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
                  label = { Text("Свой системный промпт (необязательно)", fontSize = 12.sp) },
                  placeholder = { Text("Оставьте пустым для стандартного характера...", fontSize = 12.sp) },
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
                    colors = ButtonDefaults.buttonColors(containerColor = p.ctaBg, contentColor = p.ctaFg),
                    shape = RoundedCornerShape(11.dp),
                    modifier = Modifier.weight(1f)
                  ) { Text("Применить", fontSize = 13.sp, color = p.ctaFg) }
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
          .padding(horizontal = 16.dp, vertical = 11.dp)
          .size(38.dp)
          .clip(CircleShape)
          .background(p.elevated)
          .border(1.dp, p.border, CircleShape)
          .clickable {
            if (settingsProgress < 0.5f) openSettings() else closeSettings()
          },
        contentAlignment = Alignment.Center
      ) {
        MorphingSettingsArrowIcon(
          progress = settingsProgress,
          color = p.accentText,
          size = 19.dp
        )
      }
    }
  }

  if (showLogs) {
    AlertDialog(
      onDismissRequest = { showLogs = false },
      containerColor = if (p.isLiquid) Color(if (p.isDark) 0xFF122820 else 0xFFF5FBF7) else p.elevated,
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
private fun VectorMenuIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val sw = w * 0.11f
    drawLine(color, Offset(w * 0.18f, h * 0.34f), Offset(w * 0.82f, h * 0.34f), sw, StrokeCap.Round)
    drawLine(color, Offset(w * 0.18f, h * 0.66f), Offset(w * 0.65f, h * 0.66f), sw, StrokeCap.Round)
  }
}

@Composable
private fun VectorEditIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val sw = w * 0.1f
    val path = Path().apply {
      moveTo(w * 0.22f, h * 0.78f)
      lineTo(w * 0.26f, h * 0.56f)
      lineTo(w * 0.68f, h * 0.14f)
      lineTo(w * 0.86f, h * 0.32f)
      lineTo(w * 0.44f, h * 0.74f)
      close()
    }
    drawPath(path, color = color, style = Stroke(width = sw, cap = StrokeCap.Round, join = StrokeJoin.Round))
    drawLine(color, Offset(w * 0.55f, h * 0.84f), Offset(w * 0.86f, h * 0.84f), sw, StrokeCap.Round)
  }
}

@Composable
private fun VectorStarIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val cx = this.size.width / 2f
    val cy = this.size.height / 2f
    val r = this.size.minDimension * 0.45f
    val ri = r * 0.30f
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
    drawPath(star, color = color, style = Stroke(width = this.size.minDimension * 0.11f, join = StrokeJoin.Round))
  }
}

@Composable
private fun VectorChevronDownIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val p = Path().apply {
      moveTo(w * 0.22f, h * 0.36f)
      lineTo(w * 0.50f, h * 0.66f)
      lineTo(w * 0.78f, h * 0.36f)
    }
    drawPath(p, color = color, style = Stroke(width = w * 0.13f, cap = StrokeCap.Round, join = StrokeJoin.Round))
  }
}

@Composable
private fun VectorPaperclipIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val sw = w * 0.095f
    val clip = Path().apply {
      moveTo(w * 0.76f, h * 0.42f)
      lineTo(w * 0.44f, h * 0.74f)
      cubicTo(w * 0.31f, h * 0.87f, w * 0.13f, h * 0.69f, w * 0.26f, h * 0.56f)
      lineTo(w * 0.62f, h * 0.20f)
      cubicTo(w * 0.72f, h * 0.10f, w * 0.87f, h * 0.25f, w * 0.77f, h * 0.35f)
      lineTo(w * 0.44f, h * 0.68f)
      cubicTo(w * 0.39f, h * 0.73f, w * 0.31f, h * 0.65f, w * 0.36f, h * 0.60f)
      lineTo(w * 0.65f, h * 0.31f)
    }
    drawPath(clip, color = color, style = Stroke(width = sw, cap = StrokeCap.Round, join = StrokeJoin.Round))
  }
}

@Composable
private fun VectorGlobeIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val cx = this.size.width / 2f
    val cy = this.size.height / 2f
    val r = this.size.minDimension * 0.42f
    val sw = this.size.minDimension * 0.09f
    drawCircle(color = color, radius = r, center = Offset(cx, cy), style = Stroke(width = sw))
    drawLine(color, Offset(cx - r * 0.92f, cy - r * 0.32f), Offset(cx + r * 0.92f, cy - r * 0.32f), sw, StrokeCap.Round)
    drawLine(color, Offset(cx - r * 0.92f, cy + r * 0.32f), Offset(cx + r * 0.92f, cy + r * 0.32f), sw, StrokeCap.Round)
    val arc1 = Path().apply {
      moveTo(cx, cy - r)
      cubicTo(cx - r * 0.52f, cy - r * 0.4f, cx - r * 0.52f, cy + r * 0.4f, cx, cy + r)
    }
    val arc2 = Path().apply {
      moveTo(cx, cy - r)
      cubicTo(cx + r * 0.52f, cy - r * 0.4f, cx + r * 0.52f, cy + r * 0.4f, cx, cy + r)
    }
    drawPath(arc1, color = color, style = Stroke(width = sw))
    drawPath(arc2, color = color, style = Stroke(width = sw))
  }
}

@Composable
private fun VectorBulbIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val cx = w / 2f
    val sw = w * 0.10f
    drawCircle(
      color = color,
      radius = w * 0.28f,
      center = Offset(cx, h * 0.38f),
      style = Stroke(width = sw)
    )
    drawLine(color, Offset(cx - w * 0.14f, h * 0.72f), Offset(cx + w * 0.14f, h * 0.72f), sw, StrokeCap.Round)
    drawLine(color, Offset(cx - w * 0.10f, h * 0.86f), Offset(cx + w * 0.10f, h * 0.86f), sw, StrokeCap.Round)
  }
}

@Composable
private fun VectorMicIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val cx = w / 2f
    val sw = w * 0.1f
    val cap = Path().apply {
      moveTo(cx - w * 0.14f, h * 0.48f)
      lineTo(cx - w * 0.14f, h * 0.25f)
      cubicTo(cx - w * 0.14f, h * 0.12f, cx + w * 0.14f, h * 0.12f, cx + w * 0.14f, h * 0.25f)
      lineTo(cx + w * 0.14f, h * 0.48f)
      cubicTo(cx + w * 0.14f, h * 0.61f, cx - w * 0.14f, h * 0.61f, cx - w * 0.14f, h * 0.48f)
      close()
    }
    drawPath(cap, color = color, style = Stroke(width = sw, join = StrokeJoin.Round))
    val cup = Path().apply {
      moveTo(w * 0.22f, h * 0.46f)
      cubicTo(w * 0.22f, h * 0.78f, w * 0.78f, h * 0.78f, w * 0.78f, h * 0.46f)
    }
    drawPath(cup, color = color, style = Stroke(width = sw, cap = StrokeCap.Round))
    drawLine(color, Offset(cx, h * 0.72f), Offset(cx, h * 0.88f), sw, StrokeCap.Round)
  }
}

@Composable
private fun VectorArrowUpIcon(color: Color, size: Dp) {
  Canvas(modifier = Modifier.size(size)) {
    val w = this.size.width
    val h = this.size.height
    val cx = w / 2f
    val sw = w * 0.13f
    drawLine(color, Offset(cx, h * 0.80f), Offset(cx, h * 0.22f), sw, StrokeCap.Round)
    val head = Path().apply {
      moveTo(w * 0.24f, h * 0.46f)
      lineTo(cx, h * 0.20f)
      lineTo(w * 0.76f, h * 0.46f)
    }
    drawPath(head, color = color, style = Stroke(width = sw, cap = StrokeCap.Round, join = StrokeJoin.Round))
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
          drawCircle(
            color = gearColor,
            radius = r * 0.54f,
            center = Offset(cx, cy),
            style = Stroke(width = strokeW)
          )
          drawCircle(
            color = gearColor,
            radius = r * 0.22f,
            center = Offset(cx, cy),
            style = Stroke(width = strokeW * 0.85f)
          )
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
          drawLine(
            color = arrowColor,
            start = Offset(cx - r * 0.65f, cy),
            end = Offset(cx + r * 0.62f, cy),
            strokeWidth = strokeW * 1.05f,
            cap = StrokeCap.Round
          )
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
      .clip(RoundedCornerShape(18.dp))
      .background(p.elevated)
      .border(1.dp, p.border, RoundedCornerShape(18.dp))
      .clickable(onClick = onClick)
      .padding(14.dp),
    verticalArrangement = Arrangement.spacedBy(7.dp)
  ) {
    Row(
      modifier = Modifier.fillMaxWidth(),
      horizontalArrangement = Arrangement.SpaceBetween,
      verticalAlignment = Alignment.CenterVertically
    ) {
      Box(
        modifier = Modifier
          .size(30.dp)
          .clip(RoundedCornerShape(9.dp))
          .background(p.accentSoft)
          .border(1.dp, p.border, RoundedCornerShape(9.dp)),
        contentAlignment = Alignment.Center
      ) {
        Text(icon, fontSize = 14.sp, color = p.accentText)
      }
      Text("↗", fontSize = 12.sp, color = p.muted)
    }
    Text(title, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = p.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
    Text(sub, fontSize = 11.5.sp, color = p.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
  }
}
