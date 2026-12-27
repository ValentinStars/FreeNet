<div align="center">
  <img src="web/vepene.png" width="248" alt="Valentinkas Vepene — коты на орбите">
  <h1>FreeNet 98</h1>
  <p><b>Валентикас Вепене</b> · Диспетчер подписок Xray в стиле Windows 98</p>
  <p>
    <a href="https://github.com/ValentinStars/FreeNet/releases"><img alt="Release" src="https://img.shields.io/github/v/release/ValentinStars/FreeNet?include_prereleases&style=flat-square&color=000080"></a>
    <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-007C80?style=flat-square&logo=python&logoColor=white">
    <img alt="SQLite" src="https://img.shields.io/badge/SQLite-local-16486A?style=flat-square&logo=sqlite">
    <img alt="Xray API" src="https://img.shields.io/badge/Xray-gRPC-623497?style=flat-square">
    <img alt="No frontend build" src="https://img.shields.io/badge/frontend-no_build-454545?style=flat-square">
  </p>
  <p><a href="#start">Первый запуск</a> · <a href="docs/operator.md">Настройка сервера</a> · <a href="SECURITY.md">Безопасность</a> · <a href="CHANGELOG.md">Версии</a></p>
</div>

У пользователя один телефон и два VPN-клиента. В FreeNet это один слот, две персональные ссылки и общая квота. Любое приложение можно отозвать отдельно. Администратор решает, какие приложения принадлежат одному человеку.

![Панель с тестовым пользователем в локальном режиме](docs/panel.png)

## Что умеет панель

| Действие | Результат |
| --- | --- |
| Создать подписку | По умолчанию 203 ГБ и один календарный месяц. Квота меняется вручную |
| Добавить приложение | Ссылка и QR. Пять минут на заявку и подтверждение владельца |
| Открыть «QR и ссылки» | Скопировать URL, увеличить QR, сохранить SVG, TXT или JSON |
| Продлить | Добавить месяц без сброса расхода. Для сброса есть отдельная кнопка |
| Отключить | Убрать динамический ключ через API Xray. Открытые соединения могут сохраняться |
| Переехать | Сделать зашифрованный снимок SQLite и настроек, восстановить в новой папке |

<a id="start"></a>
## Первый запуск

Для знакомства достаточно Linux и Python 3.12 с venv. Интерфейс на русском. Сборка фронтенда и Docker не требуются.

```bash
git clone https://github.com/ValentinStars/FreeNet.git
cd FreeNet
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
FREENET_HOME="$PWD/.demo" .venv/bin/python freenet.py
```

Откройте [локальную панель](http://127.0.0.1:19798/) и введите ключ из `.demo/admin.key`. В демонстрационном режиме можно изучить интерфейс, создать пользователя и получить тестовую ссылку на vpn.example.org. Для рабочих подключений нужны собственный Xray, домен и HTTPS. [Настройка и резервные копии](docs/operator.md).

## Выбор клиента

- **Base64** — начните с этого формата в [v2RayTun](https://docs.v2raytun.com/overview/supported-headers). В ответе обычные VLESS URI.
- **Raw** — те же ссылки по одной на строку.
- **Xray JSON** — два полных профиля, два с раздельной маршрутизацией и автовыбор по задержке. Импорт массива зависит от приложения и локальных файлов геоданных.

Первый запрос по приглашению возвращает 403. В панели появится заявка. Сверьте её с владельцем, подтвердите и повторите импорт. Клиент должен отправлять [HWID](https://docs.v2raytun.com/overview/device-limit), если проверка включена. Картинка в админке и [брендирование v2RayTun Premium+](https://docs.v2raytun.com/overview/about-premium%2B) настраиваются отдельно.

> Для обычной выдачи используйте QR подписки. Прямой конфиг содержит ключ и работает независимо от проверки HWID при обновлении ссылки.

## Проверки

```bash
.venv/bin/python -m unittest -v
.venv/bin/python check_local.py
```

Полный набор требует Xray в PATH, geoip.dat и geosite.dat, GnuPG, curl, rsvg-convert и ZXingReader. Тестовый Xray использует loopback. Проверка чтения QR пропускается без декодера или рендерера SVG. Для браузерного теста нужны Node.js, playwright-core и Chromium по пути /usr/bin/chromium. Из корня проекта запустите `node smoke.cjs`. Тест создаёт временную базу и занимает 19978–19979.

## Где что менять

| Файл | Назначение |
| --- | --- |
| freenet.py | HTTP, SQLite, выдача ссылок и валидация подписок |
| profiles.py | Названия, маршруты и форматы профилей |
| live.py, wire.proto | Синхронизация пользователей и счётчиков с Xray |
| web/ | Интерфейс, стили и постер |
| archive.py | Экспорт и проверка резервных копий |

В планах проверка на ARM64, отдельный экран событий с доступом только на чтение и тесты импорта на реальных телефонах. Результаты проверки одной установки нельзя переносить на все устройства и версии клиентов.
