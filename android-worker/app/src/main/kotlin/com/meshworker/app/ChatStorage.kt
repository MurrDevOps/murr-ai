package com.meshworker.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class SearchSource(
  val title: String,
  val url: String
)

data class ChatMsg(
  val role: String,
  val content: String,
  val meta: String = "",
  val sources: List<SearchSource> = emptyList(),
  val imageBase64: String? = null,
  val thinking: String = "",
  val thinkingSec: Double = 0.0,
  val isThinking: Boolean = false
)

data class ChatSession(
  val id: String,
  val title: String,
  val updatedAt: Long,
  val messages: List<ChatMsg>
)

object ChatStorage {
  private fun fileFor(context: Context, username: String): File {
    val safe = username.trim().lowercase().replace(Regex("[^a-zа-яё0-9_.-]+"), "")
    val name = if (safe.isNotEmpty()) "chats_$safe.json" else "chats.json"
    return File(context.filesDir, name)
  }

  fun load(context: Context, username: String = ""): List<ChatSession> {
    val file = fileFor(context, username)
    if (!file.exists()) return emptyList()
    return try {
      val arr = JSONArray(file.readText(Charsets.UTF_8))
      val list = mutableListOf<ChatSession>()
      for (i in 0 until arr.length()) {
        val obj = arr.getJSONObject(i)
        val msgsArr = obj.optJSONArray("messages") ?: JSONArray()
        val msgs = mutableListOf<ChatMsg>()
        for (j in 0 until msgsArr.length()) {
          val m = msgsArr.getJSONObject(j)
          val srcArr = m.optJSONArray("sources")
          val sources = mutableListOf<SearchSource>()
          if (srcArr != null) {
            for (k in 0 until srcArr.length()) {
              val s = srcArr.optJSONObject(k) ?: continue
              sources.add(SearchSource(s.optString("title", "Источник"), s.optString("url", "")))
            }
          }
          msgs.add(
            ChatMsg(
              role = m.optString("role", "user"),
              content = m.optString("content", ""),
              meta = m.optString("meta", ""),
              sources = sources,
              thinking = m.optString("thinking", ""),
              thinkingSec = m.optDouble("thinkingSec", 0.0)
            )
          )
        }
        list.add(
          ChatSession(
            id = obj.optString("id", "c_$i"),
            title = obj.optString("title", "Чат"),
            updatedAt = obj.optLong("updatedAt", 0L),
            messages = msgs
          )
        )
      }
      list
    } catch (_: Exception) {
      emptyList()
    }
  }

  fun save(context: Context, chats: List<ChatSession>, username: String = "") {
    try {
      val arr = JSONArray()
      chats.take(60).forEach { c ->
        val obj = JSONObject()
        obj.put("id", c.id)
        obj.put("title", c.title)
        obj.put("updatedAt", c.updatedAt)
        val msgsArr = JSONArray()
        c.messages.forEach { m ->
          val mo = JSONObject()
          mo.put("role", m.role)
          mo.put("content", m.content)
          if (m.meta.isNotEmpty()) mo.put("meta", m.meta)
          if (m.thinking.isNotEmpty()) {
            mo.put("thinking", m.thinking)
            if (m.thinkingSec > 0.0) mo.put("thinkingSec", m.thinkingSec)
          }
          if (m.sources.isNotEmpty()) {
            val sa = JSONArray()
            m.sources.forEach { s ->
              sa.put(JSONObject().apply {
                put("title", s.title)
                put("url", s.url)
              })
            }
            mo.put("sources", sa)
          }
          msgsArr.put(mo)
        }
        obj.put("messages", msgsArr)
        arr.put(obj)
      }
      fileFor(context, username).writeText(arr.toString(), Charsets.UTF_8)
    } catch (_: Exception) {}
  }
}
