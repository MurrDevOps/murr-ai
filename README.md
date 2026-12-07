# murr AI

> **Русский** | [English](#english)

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-teal.svg)](LICENSE)
[![Release](https://img.shields.io/badge/Release-v1.2.0-2F8476.svg)](https://github.com/MurrDevOps/murr-ai/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Android%20%7C%20Web-1f2937.svg)](#скачать-и-запустить-в-1-клик)

**murr AI** — открытая распределённая P2P-платформа для бесплатного и безлимитного общения с крупными локальными языковыми моделями (`llama.cpp` + `ggml-rpc`).

Вместо дорогих облачных подписок и закрытых серверов участники сети объединяют небольшую часть свободной видеопамяти (VRAM) и оперативной памяти (RAM) своих ПК и смартфонов в общий пул, получая взамен **быстрый и безлимитный доступ к мощному ИИ**.

---

## Скачать и запустить в 1 клик

Не нужно качать исходный код, ZIP-архивы, Python или настраивать VPN — **достаточно скачать один готовый файл из Releases**:

| Платформа | Скачать | Размер | Что внутри |
| :--- | :--- | :--- | :--- |
| **Windows 10/11 (x64)** | [**↓ Скачать murr-AI.exe**](https://github.com/MurrDevOps/murr-ai/releases/latest/download/murr-AI.exe) | ~73.5 МБ | Десктопный чат, встроенный P2P (`tsnet`), GPU/CPU-воркер, авто-резервный хост, автозапуск |
| **Android 8+ (arm64)** | [**↓ Скачать MeshWorker.apk**](https://github.com/MurrDevOps/murr-ai/releases/latest/download/MeshWorker.apk) | ~16.5 МБ | Подписанное релизное приложение, чат, встроенный P2P (`tsnet`), фоновый RPC-воркер |

**Как начать за 30 секунд:**
1. Скачайте и запустите `murr-AI.exe` (Windows) или установите `MeshWorker.apk` (Android).
2. Придумайте **ник и пароль** — история ваших чатов будет привязана к вашему аккаунту.
3. Выберите ползунком, сколько свободной памяти/VRAM готовы выделить сети (максимум ограничен 70%, чтобы устройство не тормозило).
4. Всё готово — приложение само найдёт живой узел сети и откроет чат.

---

## Зачем это нужно и почему это круто

- **Полностью открытый исходный код (AGPL-3.0)** — каждый файл (сервер, веб-клиент, ПК-приложение, Android-приложение и Go P2P-мост) открыт для аудита. Вы точно видите, что запускаете: никаких скрытых майнеров, телеметрии или сбора лишних данных.
- **Один файл вместо сложной настройки** — внутри `.exe` и `.apk` уже встроен пользовательский P2P-мост на базе `tsnet` (Tailscale). Друзьям не нужно ничего устанавливать дополнительно, пробрасывать порты или разбираться в IP-адресах.
- **Автономная живучая сеть (Floating Host)** — сеть не привязана к одному компьютеру. Если главный ПК выключен или переведён в тихий режим «Только Хранилище (0% GPU)», резервный ПК-узел с моделью автоматически подхватывает генерацию, а все чаты и отзывы синхронизируются обратно в Хранилище, когда главный узел возвращается в сеть.
- **Отвечает всем одновременно + авто-масштабирование** — движок работает в режиме `Continuous Batching` (`--cont-batching`) и автоматически увеличивает число параллельных слотов ответов (`-np 4 → 6 → 8 → 12`) по мере роста пула памяти и видеокарт в сети. Если локальные слоты заняты, запросы переливаются на свободные ПК-хосты или встают в справедливую FIFO-очередь с живым счётчиком позиции (`⏳ В очереди`).
- **Криптографическая защита владельца (Ed25519)** — сеть остаётся автономной, но её невозможно угнать. Управление глобальной моделью, кик/бан узлов, режим `0% GPU` и просмотр админ-панели защищены подписью Ed25519 (`admin_secret.key` хранится только у владельца и никогда не попадает в сборки).
- **Удобный чат для реальной работы** — подсветка кода, LaTeX-формулы, **прикрепление текстовых файлов и исходного кода (📎)** прямо в диалог (Web, Windows, Android), личная история чатов с облачным бэкапом, тёмная/светлая тема, обратная связь и автопроверка обновлений (`/api/version`).

---

## Как это работает (Архитектура)

```text
[ Пользователи: Web / Windows EXE / Android APK ]
            │
            ├── Авто-поиск хоста: встроенный P2P (tsnet) / LAN UDP / Cloud Beacon / Cloudflare
            ▼
[ Главный или Дежурный Хост (app.py / FloatingHost) ]
  ├── Авторизация (PBKDF2-SHA256) + Rate Limiter (HTTP 429)
  ├── Умный планировщик пула памяти (3 уровня: VRAM → RAM → локальный GPU)
  ├── Авто-масштабирование слотов (-np 4..12) + FIFO-очередь + перелив на другие хосты
  ├── Хранилище чатов, фидбэка и Админ-панель (защита Ed25519)
  └── Движок llama.cpp (CUDA / Vulkan / CPU + ggml-rpc)
            │
            ▼ (WebSocket RPC-туннель / P2P)
[ Узлы пула памяти: ПК (VRAM / RAM) и смартфоны (RAM) ]
```

### Безопасность сети
- **Tailscale ACL (`grants`)**: в [tailscale-acl.json](tailscale-acl.json) описана строгая изоляция — клиентские устройства (`tag:murr-client`) имеют доступ **только** к TCP-портам `7860` (чат/API) и `50052` (RPC-пул) и не видят RDP, SMB, SSH или файлы хоста.
- **Секреты вне репозитория**: `admin_secret.key`, `.env`, Android keystore (`*.jks`) и логи пользователей (`chat_logs/`) полностью исключены через `.gitignore`.

---

## Сборка из исходников (для разработчиков)

### 1. Подготовка окружения
Скопируйте `.env.example` в `.env`:
```bash
cp .env.example .env
```
При необходимости укажите в `.env` свой `MURR_TSNET_KEY` (Tailscale Auth Key с флагами `Reusable`, `Ephemeral` и тегом `tag:murr-client`) и `MURR_KEYSTORE_PASS` (для подписания релизного APK).

### 2. Запуск главного сервера (хоста)
```bash
python app.py
```
Полезные флаги:
- `--no-tunnel` — запуск без Cloudflare Tunnel (только локально + Tailscale P2P).
- `--vault-only` — режим «Только Хранилище и Админ-контроль» (**0% нагрузки на GPU**, генерация передаётся дежурным узлам сети).
- `--no-browser` — не открывать браузер автоматически.

### 3. Сборка Windows-клиента (`murr-AI.exe`)
```bash
cd pc-worker
pyinstaller --clean --noconfirm murr-AI.spec
```

### 4. Сборка Android-клиента (`MeshWorker.apk`)
```bash
cd android-worker
./gradlew assembleRelease
```

---

<a name="english"></a>

# murr AI (English)

> [Русский](#murr-ai) | **English**

**murr AI** is an open-source, distributed P2P platform for running and sharing large local LLMs (`llama.cpp` + `ggml-rpc`) across desktop PCs and Android phones.

Instead of paying for closed cloud APIs, participants contribute a small slice of idle VRAM or RAM to a shared memory pool and get **free, unlimited access to local AI models**.

### One-Click Downloads (No Setup Required)

You do **not** need to download the source code ZIP or install Python — grab a single self-contained binary from **GitHub Releases**:

- **Windows 10/11 (x64):** [**↓ Download murr-AI.exe**](https://github.com/MurrDevOps/murr-ai/releases/latest/download/murr-AI.exe) (~73.5 MB)
- **Android 8+ (arm64):** [**↓ Download MeshWorker.apk**](https://github.com/MurrDevOps/murr-ai/releases/latest/download/MeshWorker.apk) (~16.5 MB, release-signed)

Just launch the app, create a username + password, pick how much idle memory/VRAM you'd like to share (capped at 70%), and start chatting.

### Key Highlights

- **100% Open Source (GNU AGPL-3.0)** — fully auditable server, web UI, Windows desktop app, Android app, and Go `tsnet` P2P bridge. No hidden telemetry, no miners, and no proprietary forks locking away improvements.
- **Zero-Config Embedded P2P** — built-in Tailscale `tsnet` bridge inside both `.exe` and `.apk`, paired with strict port-level ACL isolation ([tailscale-acl.json](tailscale-acl.json): only TCP `7860` and `50052` are exposed).
- **Self-Healing Autonomous Network (Floating Host)** — if the main PC goes offline or switches to **Vault-Only (0% GPU)** mode, any standby PC with a local `.gguf` model automatically takes over inference and syncs queued chat logs & feedback back when the primary host returns.
- **Multi-User Concurrency & Auto-Scaling** — uses `llama.cpp` Continuous Batching (`--cont-batching`) with dynamic slot scaling (`-np 4 → 6 → 8 → 12`) based on total pool memory and connected GPUs, overflow routing to peer hosts, and a fair FIFO queue with live position updates.
- **Cryptographic Owner Control (Ed25519)** — network administration, model switching, node kick/ban, and the admin dashboard (users & feedback) are protected by Ed25519 signatures; private keys are never bundled in releases.
- **Feature-Rich Chat** — code highlighting, LaTeX math, **file & source code attachments (📎)** across Web, Windows, and Android, per-user cloud-synced chat history, rate limiting, Windows autostart, and automatic update notifications (`/api/version`).

### License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see the [LICENSE](LICENSE) file for details.
