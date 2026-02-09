# WLED Stair

GUI-приложение для управления WLED с модульными источниками данных.

## Что реализовано

- `manual`:
  - в `Data Source -> Manual Input` ползунок `Position (0-100%)` задает входную позицию объекта вручную;
  - `Counted Position` показывает итоговую позицию после учета `Offset`.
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

## Эффекты (General Settings)

- `Частичная подсветка`:
  - подсвечиваются только диоды рядом с позицией объекта;
  - настраивается число диодов в обе стороны от позиции.
- `Подстветка со стороны`:
  - при появлении объекта определяется сторона появления;
  - за 4 секунды зажигается лента по порядку с противоположной стороны;
  - после разгорания лента остается включенной, пока объект в зоне.
- `Подстветка от цента`:
  - при появлении объекта за 4 секунды лента загорается от центра к краям по порядку.
- `Подстветка к центру`:
  - при появлении объекта за 4 секунды лента загорается от краев к центру по порядку.
- `Offset (-50..50)%`:
  - сдвиг итоговой позиции объекта, если лента лежит неравномерно относительно датчика.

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

Секреты (`Home Assistant token`, `MQTT password`) сохраняются в системное хранилище ключей
(через `keyring`) и не должны храниться в `settings.json`.
Если keyring недоступен, используется fallback в `settings.json`.
В блоке `INFO` отображается `Secrets storage`:
- `System keychain` - секреты в хранилище ОС.
- `settings.json (fallback)` - секреты в файле настроек (показывается красным).

Формат:

```json
{
  "source_mode": "manual",
  "effect_mode": "partial",
  "position_offset_percent": 0,
  "partial_leds_each_side": 10,
  "lit_count": 10,
  "position_percent": 0,
  "sources": {
    "manual": {},
    "home_assistant_ws": {
      "url": "http://homeassistant.local:8123",
      "token": "",
      "token_secret_key": "home_assistant_ws.token",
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
      "password_secret_key": "mqtt.password",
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
