package com.meshworker.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class ChatMsg(
  val role: String,
  val content: String,
  val meta: String = ""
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
          msgs.add(
            ChatMsg(
              role = m.optString("role", "user"),
              content = m.optString("content", ""),
              meta = m.optString("meta", "")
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
          msgsArr.put(mo)
        }
        obj.put("messages", msgsArr)
        arr.put(obj)
      }
      fileFor(context, username).writeText(arr.toString(), Charsets.UTF_8)
    } catch (_: Exception) {}
  }
}
