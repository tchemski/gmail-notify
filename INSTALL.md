# Установка и настройка gmail-notify

Модуль-кнопка для панели **Waybar** (Sway/Linux): показывает число непрочитанных
письма Gmail в выбранных вкладках-категориях и шлёт локальное уведомление при
новой почте.

## Что нужно

- Linux с **Waybar** (проверялось на Sway; другие композиторы с Waybar тоже подойдут)
- **Python 3** (только стандартная библиотека, ничего ставить через pip не нужно)
- **Nerd Font** в шрифте панели (для иконки ✉; без него будет пустой квадратик)
- **mako** (или другой демон уведомлений) + `notify-send` — для всплывающих уведомлений (опционально)
- Аккаунт Gmail

Скрипт читает `poll_interval` модуля из конфига Waybar (единый источник истины).
Без Waybar он тоже работает (проверка по умолчанию раз в 300 сек), но задуман
как модуль панели.

## 1. Разложить файлы

```bash
mkdir -p ~/.config/sway/scripts ~/.config/gmail-notify
cp scripts/gmail-check.py scripts/gmail-oauth.py scripts/gmail-mark-read.py ~/.config/sway/scripts/
chmod +x ~/.config/sway/scripts/gmail-*.py
```

## 2. OAuth-доступ к Gmail (без 2FA)

Нужен свой OAuth-клиент в Google Cloud Console.

1. Открой https://console.cloud.google.com и создай проект.
2. **Google Auth Platform → Get started**: название приложения, свой email,
   аудитория **External** (для личного Gmail).
3. **Audience → Test users**: добавь свой Gmail-адрес.
4. **Data access → Add or remove scopes**: добавь `https://mail.google.com/`.
5. **Credentials → Create client** (OAuth client ID):
   тип **Desktop app**, имя любое. Скачай JSON-файл с client_id и client_secret.
6. Положи JSON в конфиг-папку:

   ```bash
   mv ~/Downloads/client_secret_*.json ~/.config/gmail-notify/
   ```

7. Один раз авторизуйся:

   ```bash
   ~/.config/sway/scripts/gmail-oauth.py auth
   ```

   Скрипт спросит Gmail-адрес, откроет браузер; после согласия токен
   сохранится в `~/.config/gmail-notify/oauth-token.json` (права 600) и будет
   обновляться автоматически.

> Пока приложение в статусе **Testing**, токен живёт 7 дней. Чтобы не
> переавторизовываться каждую неделю, заполни Branding (домашняя страница,
> политика приватности, authorized domain) и нажми **Publish app** в Audience.
> Верификация для личного приложения не требуется: при входе один раз будет
> предупреждение «Google hasn't verified this app» → Advanced → Go to app.

## 3. Модуль Waybar

В `~/.config/waybar/config.jsonc` добавь модуль в нужный блок
(например, `modules-right`) и его описание:

```jsonc
"custom/gmail": {
    "format": "{}",
    "return-type": "json",
    "poll_interval": 300,         // частота проверки, сек (читает наш скрипт)
    "exec": "~/.config/sway/scripts/gmail-check.py --daemon",
    "exec-if": "test -f ~/.config/gmail-notify/oauth-token.json -o -f ~/.config/gmail-notify/credentials",
    "tooltip": true,
    "exec-on-event": false,       // не перезапускаем continuous-скрипт после клика
    "on-click": "kill -USR1 $(cat ~/.cache/gmail-notify/daemon.pid); ~/.config/sway/scripts/gmail-open.sh"
}
```

`scripts/gmail-open.sh` (положить рядом со скриптами):

1. Через Sway IPC ищет окно Chrome с Gmail в заголовке (активная вкладка) —
   если нашёл, просто фокусирует его (`swaymsg focus`).
2. Иначе ищет Gmail среди **всех** вкладок по файлам сессии Chrome
   (`~/.config/google-chrome/*/Sessions/Session_*`, где записаны URL вкладок,
   включая неактивные).
3. Фокусирует окно Chrome и перебирает вкладки клавишей `Ctrl+Tab` (через
   `xdotool`), пока заголовок окна не станет Gmail. Новую вкладку через
   `xdg-open` открывает **только если** Gmail в сессии не найден — так
   не создаются дубликаты. Без Sway/xdotool остаётся только `xdg-open`.

Без Sway работает упрощённо: сразу `xdg-open`. Для Chrome с CDP-портом
(`--remote-debugging-port`) схема была бы точнее, но у тебя порт не включён.

Модуль работает как **continuous script**: долгоживущий процесс сам печатает
JSON-строки в stdout, и Waybar обновляет панель по каждой строке, **не
перезапуская** скрипт. TIMER проверки живёт внутри процесса и сбрасывается при
клике.

- **ЛКМ** — `SIGUSR1` процессу: сбросить счётчик в 0, закрыть Gmail-уведомления
  и открыть Gmail. Проверка почты при клике **не выполняется**; следующая
  будет через `poll_interval / 2` от клика. Если письма не прочитаны, число и
  уведомление придут снова.
- Сброс счётчика не отмечает письма прочитанными в Gmail (для этого см. п. 6).
- `~/.cache/gmail-notify/daemon.pid` — PID процесса, `last_check` — время
  последней реальной проверки (полезно для отладки).

Стиль в `~/.config/waybar/style.css` (по желанию):

```css
#custom-gmail.has-mail { color: #f67400; font-weight: bold; }
#custom-gmail.error   { color: #c0392b; }
```

Перезагрузи Waybar:

```bash
pkill -SIGUSR2 waybar
```

## 4. Какие письма считаются

В начале `gmail-check.py`:

```python
TARGETS = [
    ("Несортированные", "category:primary is:unread in:inbox"),
    ("Оповещения", "category:updates is:unread in:inbox"),
]
```

Это обычные запросы Gmail-поиска. Примеры замены:

- только от людей: `"category:primary is:unread in:inbox"`
- всё непрочитанное во входящих: `"is:unread in:inbox"`
- всё непрочитанное везде: `"is:unread"`

## 5. Уведомления

При росте числа непрочитанных скрипт вызывает `notify-send -a Gmail ...`;
демон уведомлений (mako) показывает всплывашку. Клик по кнопке закрывает
именно Gmail-уведомления через `makoctl` (остальные не трогает).

## 6. Массовая отметка «прочитано»

```bash
# посмотреть, ничего не меняя
~/.config/sway/scripts/gmail-mark-read.py --dry-run

# отметить всё непрочитанное во «Входящих»
~/.config/sway/scripts/gmail-mark-read.py --yes

# только вкладка «Оповещения»
~/.config/sway/scripts/gmail-mark-read.py --query 'category:updates is:unread in:inbox' --yes

# всё непрочитанное во всей почте
~/.config/sway/scripts/gmail-mark-read.py --mailbox ALL --query 'is:unread' --yes
```

## 7. Частые проблемы

| Симптом | Причина / решение |
|---|---|
| `403: access_denied` при авторизации | Gmail не добавлен в Test users (Audience) или в браузере другой аккаунт |
| Кнопка «Publish app» неактивна | На Branding не хватает домашней страницы, ссылки на политику приватности и authorized domain |
| «Missing domain: github.com» | Authorized domain не совпадает с доменом ссылок — добавь ровно тот домен, где лежат страницы |
| Токен протух через 7 дней | Приложение осталось в Testing — опубликуй его (Publish app) |
| Модуль не появляется в панели | `exec-if` не проходит: нет `oauth-token.json`/`credentials`; проверь `gmail-check.py` вручную |
| Пустой квадрат вместо иконки | В шрифте панели нет Nerd Font |
| Клик не обновляет модуль | Нет `--daemon` в `exec` или `SIGUSR1` не доходит до процесса; проверь `~/.cache/gmail-notify/daemon.pid` |
