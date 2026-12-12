#!/bin/sh
# Сделать Gmail активным: перебрать вкладки Chrome (включая неактивные) и
# переключиться на Gmail, не создавая дубликат. Новая вкладка — только если
# Gmail в Chrome вообще нет.
URL='https://mail.google.com/mail/u/0/#inbox'

chrome_id() {
    command -v swaymsg >/dev/null 2>&1 || return 0
    swaymsg -t get_tree 2>/dev/null | jq -r '
        [.. | objects
         | select(.type == "con")
         | select((.name // "") | test("Google Chrome"; "i"))
         | .id] | first // empty'
}

chrome_title() {
    command -v swaymsg >/dev/null 2>&1 || return 0
    swaymsg -t get_tree 2>/dev/null | jq -r '
        [.. | objects
         | select(.type == "con")
         | select((.name // "") | test("Google Chrome"; "i"))
         | .name] | first // empty'
}

focus_chrome() {
    id=$(chrome_id)
    [ -n "$id" ] && swaymsg "[con_id=$id] focus" >/dev/null 2>&1
}

# Есть ли Gmail вообще — смотрим URL всех вкладок в файлах сессии Chrome
found=no
for f in "$HOME"/.config/google-chrome/*/Sessions/Session_*; do
    [ -f "$f" ] || continue
    if grep -aqi 'mail.google.com' "$f"; then
        found=yes
        break
    fi
done

if [ "$found" = yes ] && command -v swaymsg >/dev/null 2>&1 &&
   command -v xdotool >/dev/null 2>&1; then
    focus_chrome
    first=$(chrome_title)
    # Перебираем вкладки Ctrl+Tab, пока не вернёмся к исходной.
    # Первая проверка — текущая вкладка, отдельного шага для неё нет.
    i=0
    while [ "$i" -lt 30 ]; do
        title=$(chrome_title)
        case "$title" in
            *Gmail*) exit 0 ;;
        esac
        xdotool key --clearmodifiers ctrl+Tab >/dev/null 2>&1
        sleep 0.25
        title=$(chrome_title)
        case "$title" in
            *Gmail*) exit 0 ;;
        esac
        [ "$title" = "$first" ] && break
        i=$((i + 1))
    done
fi

# Gmail не найден — открываем новую вкладку
xdg-open "$URL" >/dev/null 2>&1
sleep 1
focus_chrome
exit 0
