# WLED Stair

GUI-приложение для управления WLED с модульными источниками данных.

## Что реализовано

- `manual`:
  - ползунок `Lit LEDs` задает длину светящейся зоны;
  - ползунок `Position` задает место свечения.
- `home_assistant_ws`:
  - подписка на Home Assistant через `/api/websocket`;
  - значение сенсора мапится в позицию `0..100%`;
  - поддержка `invert`;
  - `unknown`/`unavailable`/нечисловые значения обрабатываются как неизвестные;
  - при значении вне `min..max` подсветка плавно гаснет.
- `mqtt`:
  - подписка на MQTT topic;
  - вход: число в payload или JSON `{ "value": ... }` / `{ "state": ... }`;
  - маппинг `min..max -> 0..100%` позиции;
  - поддержка `invert`;
  - `unknown`/`unavailable`/нечисловые значения обрабатываются как неизвестные;
  - при значении вне `min..max` подсветка плавно гаснет.

Важно: все источники управляют именно `Position` (местом свечения), не яркостью.
Для источников с соединением (`home_assistant_ws`, `mqtt`) в их блоках настроек показывается текущий статус (`[INFO]`, `[OK]`, `[WARN]`, `[ERROR]`).
Там же выводятся последние полученные значения: `Last raw`, `Last numeric`, `Last position`.

## Структура проекта

- `/Users/idobryak/OpenAi/projects/wled-stair/main.py` - точка входа
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/app.py` - GUI и интеграция с WLED
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/settings.py` - загрузка/сохранение настроек
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/control_sources/base.py` - контракт источника
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/control_sources/manual.py` - manual + его параметры
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/control_sources/home_assistant_ws.py` - HA WS + его параметры
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/control_sources/mqtt.py` - MQTT + его параметры
- `/Users/idobryak/OpenAi/projects/wled-stair/wled_stair/control_sources/registry.py` - реестр источников

## Настройки

Настройки сохраняются в `/Users/idobryak/OpenAi/projects/wled-stair/settings.json`.

Формат:

```json
{
  "source_mode": "manual",
  "lit_count": 10,
  "position_percent": 0,
  "sources": {
    "manual": {},
    "home_assistant_ws": {
      "url": "http://homeassistant.local:8123",
      "token": "",
      "entity_id": "sensor.stair_distance",
      "min_value": 0,
      "max_value": 400,
      "invert": false
    },
    "mqtt": {
      "host": "localhost",
      "port": 1883,
      "topic": "stairs/distance",
      "username": "",
      "password": "",
      "use_tls": false,
      "qos": 0,
      "min_value": 0,
      "max_value": 400,
      "invert": false
    }
  }
}
```

Параметры каждого источника лежат в его модуле как `DEFAULT_CONFIG`.

## Запуск

```bash
uv run python main.py
```

или

```bash
python main.py
```
