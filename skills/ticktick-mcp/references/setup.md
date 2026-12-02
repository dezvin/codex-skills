# Подключение официального TickTick MCP

Используй этот файл только если MCP-сервер `ticktick` ещё не подключён или пользователь просит настроить интеграцию с нуля.

- Официальный endpoint (Streamable HTTP): `https://mcp.ticktick.com/`
- Поддерживаемая авторизация: OAuth 2.0 (рекомендуется, без статических токенов) или Bearer Token.
- Никогда не проси пользователя отправлять API-токен в чат; при выборе Bearer Token пользователь вставляет его напрямую в локальный конфиг клиента.

## Вариант 1: Google Antigravity

1. Открой глобальный конфиг `~/.gemini/config/mcp_config.json` (не затирай существующие серверы) и добавь блок `ticktick`:

```json
{
  "mcpServers": {
    "ticktick": {
      "serverUrl": "https://mcp.ticktick.com/",
      "disabledTools": [
        "get_tool_details",
        "search",
        "fetch",
        "get_task_attachment_download_url"
      ]
    }
  }
}
```

Зачем нужен `disabledTools`:
- `get_tool_details` дублирует локальную JSON-схему клиента и раздувает ответ в 3–14 раз;
- `search` и `fetch` дублируют `search_task` и `get_task_by_id`;
- `get_task_attachment_download_url` требует TickTick Premium (если у пользователя Premium и нужны вложения, этот пункт можно убрать из `disabledTools`).

2. **Авторизация через OAuth (предпочтительно):**
   - В Antigravity открой **Customizations → Installed → MCP Servers** и нажми обновление/Refresh.
   - Нажми **Authenticate** рядом с `ticktick`, войди в TickTick в браузере, скопируй код авторизации и вставь его в поле **Enter authorization code → Submit**.
3. **Резервный способ (Bearer Token), если OAuth не сработал:**
   - В веб-версии TickTick открой **Settings → Account & Security → API Token** и скопируй токен.
   - Пользователь самостоятельно добавляет в секцию `ticktick` в `~/.gemini/config/mcp_config.json` блок:
     ```json
     "headers": {
       "Authorization": "Bearer YOUR_TOKEN_HERE"
     }
     ```
   - Сохранить файл и нажать **Restart / Refresh** у сервера `ticktick`.

## Вариант 2: OpenAI Codex

1. Выполни команду подключения официального MCP-сервера:
   ```bash
   codex mcp add ticktick --url https://mcp.ticktick.com
   ```
2. Заверши OAuth-авторизацию в браузере по подсказке клиента.

## Проверка подключения (безопасно, только чтение)

После подключения и перезапуска/новой сессии выполни безопасный вызов `list_projects`. Если вернулся список проектов (включая виртуальный `inbox`) без ошибок авторизации, интеграция готова. Не создавай тестовые задачи без разрешения пользователя.

## Опционально: контроль обновлений MCP (Antigravity)

Если в Antigravity также установлен скилл `mcp-navigator-sync`, зарегистрируй `ticktick` для автоматического отслеживания изменений схем и пересмотра `disabledTools`.
