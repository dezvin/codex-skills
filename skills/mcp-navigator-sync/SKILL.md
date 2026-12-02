---
name: mcp-navigator-sync
description: >-
  Audits and maintains MCP navigation skills, baselines, and disabledTools when
  a connected MCP server's tools, schemas, or instructions change. Use when
  drift is reported for a tracked MCP server, when reviewing disabledTools, or
  when explicitly asked to sync or check MCP skill compatibility. Don't use for
  ordinary MCP operations (use the server's navigation skill directly).
---

# MCP Navigator Sync

Сопровождай навигационные скиллы MCP-серверов на основе структурного diff, без лишних правок и без изменения реальных пользовательских данных в MCP. Автоматический мониторинг локального кэша схем и хуков сейчас поддерживает **Google Antigravity** (Python 3.10+, без сторонних библиотек); целевой навигационный скилл может лежать в любой локальной папке.

Скрипт обслуживания внутри папки этого скилла: `scripts/mcp_drift.py`.
Локальный реестр и состояние хранятся в `~/.gemini/config/mcp-sync/` (вне папок скиллов).

## Первичная настройка (один раз для нового MCP-сервера в Antigravity)

1. Убедись, что целевой MCP-сервер уже подключён в Antigravity и его схемы сохранены в локальном кэше `~/.gemini/antigravity/mcp/<server>/`.
2. Зарегистрируй сервер и путь к его навигационному скиллу (для TickTick доступен `--preset ticktick`):
   ```bash
   python scripts/mcp_drift.py register <server> --skill-dir "<path-to-skill-dir>" [--preset ticktick]
   ```
3. Установи глобальные хуки Antigravity (`SessionStart` и `PreToolUse`, существующие хуки сохраняются):
   ```bash
   python scripts/mcp_drift.py install-hooks
   ```
4. Зафиксируй стартовый baseline:
   ```bash
   python scripts/mcp_drift.py accept <server> --summary "Initial baseline"
   ```

## Порядок работы при дрейфе или ревизии

### 1. Получи актуальный срез состояния и diff
1. Выполни `python scripts/mcp_drift.py status` и `python scripts/mcp_drift.py diff <server>`.
2. Если `health != "ok"` (`unavailable`, `incomplete_writing`, `incomplete_corrupt`, `incomplete_suspicious`), **не трактуй это как удаление инструментов**, не правь скилл и не обновляй baseline; сообщи диагностику.
3. Если запрошена ревизия отключённых инструментов, обнаружены ошибки в работе MCP или сработали `disabled_review_triggers`, выполни `python scripts/mcp_drift.py review-disabled <server>`.
4. Прочитай целевой `SKILL.md` по пути `skill_dir` из `~/.gemini/config/mcp-sync/registry.json`.

### 2. Классифицируй влияние и выбери режим действия

- **Незначимые изменения (`minor` — косметические правки описаний у инструментов, не влияющих на маршрутизацию и правила скилла):**
  1. Убедись, что ни одно правило целевого скилла и ни один `disabledTool` не затронуты.
  2. При необходимости выполни безопасные read-only smoke-проверки из `registry.json`.
  3. Зафиксируй новый baseline командой `accept <server> --outcome auto_accepted --summary "..."`.

- **Однозначные технические изменения (`technical` — уточнение имени параметра, диапазона, enum, лимита или добавление нового инструмента без смены полномочий, методологии и `disabledTools`):**
  1. Сначала сделай резервную копию: `backup <server>`.
  2. Внеси минимальную точечную правку в целевой `SKILL.md` (сохраняя компактность и переносимость без клиентских путей).
  3. Проверь обновлённый скилл:
     - структурная проверка (`quick_validate.py`, если доступен системный валидатор Codex);
     - согласованность `description` и маршрутизации;
     - безопасные read-only проверки при наличии (не изменяя реальные данные).
  4. Если проверка провалилась — откати изменения через `rollback <server>` и переведи разбор на согласование.
  5. При успехе зафиксируй baseline: `accept <server> --outcome updated_skill --summary "..."`, и укажи в отчёте `backup_id` на случай ручного отката.

- **Существенные изменения (`review_required` — удаление упомянутого в скилле инструмента, ломка контракта API, изменение `instructions.md`, срабатывание `disabled_review_triggers`, необходимость менять `disabledTools`, границы поведения, полномочия или пользовательские правила):**
  1. **Не изменяй** скилл, `mcp_config.json`, права и baseline автоматически.
  2. Зафиксируй факт анализа: `mark-analyzed <server> --outcome awaiting_user_approval --summary "..."` (незакрытый дрейф `pending_drift` останется в `state.json`).
  3. Подготовь пользователю краткую сводку изменений, оценку влияния и конкретные варианты решения с рекомендацией.

### 3. Пересмотр отключённых инструментов (`disabledTools`)
- Полезность и поведение отключённых инструментов могут меняться без изменения их собственных JSON-схем.
- Пересматривай решение при любом из условий: изменились схема/описание самого инструмента, изменились `instructions.md` или парные инструменты (`peer_tools`), зафиксированы ошибки MCP в работе, либо пользователь запросил ревизию.
- Для проверки поведения `get_tool_details` или иных отключённых инструментов согласуй временное включение или диагностику в отдельном клиенте; никогда не включай отключённые инструменты автоматически.

## Жёсткие запреты
- Никогда не расширяй полномочия, не включай `disabledTools` и не меняй пользовательские правила без явного согласования.
- Никогда не изменяй реальные задачи/данные в MCP во время проверок совместимости.
- Никогда не вызывай `accept <server>`, пока совместимость не оценена и проверки не пройдены.
