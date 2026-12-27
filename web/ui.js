"use strict";
const $ = (s) => document.querySelector(s),
  dlg = $("dialog"),
  esc = (s) =>
    String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;"),
  date = (t) =>
    new Date(t * 1000).toLocaleString("ru", {
      timeZone: "Asia/Almaty",
      dateStyle: "short",
      timeStyle: "short",
    });
let data,
  selected = 0,
  key = "",
  timer;
function error(e) {
  const el = dlg.open ? $(".err") : $("#message");
  el.hidden = false;
  el.textContent = e.message;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), 4500);
}
async function api(body) {
  const res = await fetch("/api", {
    method: body ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (res.status === 401) throw Error("Неверный ключ администратора");
  if (res.status === 429)
    throw Error("Слишком много запросов. Подождите минуту");
  const r = await res.json();
  if (!res.ok) throw Error(r.error || "Ошибка сервиса");
  return r;
}
const btn = (op, text, id = 0, sel = false) =>
  `<button data-op="${op}" data-id="${id}" class="${sel ? "sel" : ""}">${esc(text)}</button>`;
const status = (s) =>
  !s.enabled
    ? "Приостановлена"
    : s.until <= Date.now() / 1000
      ? "Истекла"
      : s.up + s.down >= s.quota
        ? "Лимит исчерпан"
        : "Активна";
const used = (s) =>
  ((s.up + s.down) / 1e9).toFixed(2) + " / " + s.quota / 1e9 + " ГБ";
const current = () => data.subs.find((s) => s.id === selected);
function draw() {
  const s = current(),
    list = data.subs;
  $("#tree").innerHTML =
    btn("select", "📂 Все подписки", 0, !s) +
    list.map((a) => btn("select", "└ 👤 " + a.name, a.id, a === s)).join("");
  $("#online").textContent = data.ready
    ? "🟢 FreeNet · Xray запущен"
    : "⚠ Только панель · выдача профилей отключена";
  $("#count").textContent =
    "Подписок " + list.length + "  •  Устройств " + data.devices.length;
  $("#clock").textContent = date(Date.now() / 1000);
  const view = $("#view");
  if (!s) {
    view.innerHTML =
      `<h2>Подписки</h2>` +
      (list.length
        ? `<div class="paper"><table><tr><th>Имя</th><th>Расход</th><th>До (Алматы)</th><th>Состояние</th></tr>${list.map((a) => `<tr><td>${btn("select", a.name, a.id)}</td><td>${used(a)}</td><td>${date(a.until)}</td><td>${status(a)}</td></tr>`).join("")}</table></div>`
        : `<fieldset><legend>Первый запуск</legend><h3>Создайте подписку для первого пользователя</h3><p>По умолчанию у него будет 203 ГБ на месяц и один слот для телефона или компьютера.</p>${btn("create", "Создать подписку…")}</fieldset>`) +
      `<h3>Последние события</h3><div class="paper">${journal(5)}</div>`;
    return;
  }
  const ds = data.devices.filter((d) => d.sid === s.id);
  view.innerHTML = `<h2>👤 ${esc(s.name)} · ${status(s)}</h2>
 <div class="actions">${btn("edit", "Свойства")}${btn("renew", "Продлить на месяц", s.id)}${btn("toggle", s.enabled ? "Остановить" : "Включить", s.id)}${btn("reset", "Сбросить расход", s.id)}</div>
 <fieldset><legend>До ${date(s.until)} · Алматы</legend>${used(s)}<progress value="${s.up + s.down}" max="${s.quota}"></progress></fieldset>
 <h3>Устройства · ${ds.length} из ${s.slots}</h3>
 ${ds
   .map(
     (d) => `<fieldset><legend>📱 ${esc(d.name)}</legend>
 ${data.apps
   .filter((a) => a.did === d.id)
   .map(
     (
       a,
     ) => `<div class="paper">${esc(a.ua || "Ожидание клиента")} · ${esc(a.model)} · ${a.fmt} · ${a.strict ? "HWID" : "Только токен"}
${a.status === "active" ? "Подтверждено · обновлено " + date(a.seen) : a.deadline < Date.now() / 1000 ? "Приглашение истекло" : "До " + date(a.deadline)} <div class="actions">${a.status === "pending" && a.deadline > Date.now() / 1000 ? btn("approve", "Подтвердить", a.id) : ""}${a.status === "active" || a.deadline > Date.now() / 1000 ? btn("export", "QR и ссылки", a.id) : ""}${btn("revoke", "Отозвать", a.id)}</div></div>`,
   )
   .join("")}
 <div class="actions">${btn("invite", "＋ Приложение", d.id)}${btn("remove", "Удалить устройство", d.id)}</div></fieldset>`,
   )
   .join("")}
 ${ds.length < s.slots ? btn("device", "＋ Устройство", s.id) : ""}
 <h3>Карточка подписки</h3><div class="paper"><img class="avatar" src="/vepene.png" alt=""><b>${esc(s.title)}</b>\n${esc(s.note)}\n\n${JSON.parse(
   s.profiles,
 )
   .map((k) => esc(data.names[k]))
   .join("\n")}</div>`;
}
const ops = {
  create: "Создание",
  edit: "Изменение",
  reset: "Сброс расхода",
  invite: "Приглашение",
  approve: "Подтверждение",
  remove: "Удаление устройства",
  revoke: "Отзыв",
  toggle: "Смена статуса",
  renew: "Продление",
  device: "Новое устройство",
};
function journal(n) {
  return (
    data.events
      .slice(0, n)
      .map(
        (a) =>
          date(a.t) + "  " + esc(a.msg.replace(/^\w+/, (w) => ops[w] || w)),
      )
      .join("\n") || "Событий пока нет"
  );
}
async function refresh() {
  data = await api();
  draw();
  $("#login").hidden = true;
  $("#desk").hidden = false;
}
function modal(title, body, save) {
  $("#modal").innerHTML =
    `<h2>${esc(title)}</h2><form>${body}<p class="err" role="alert"></p>${save ? "<button>Сохранить</button>" : ""}</form>`;
  if (save)
    $("#modal form").onsubmit = async (e) => {
      e.preventDefault();
      const b = e.target.querySelector("button");
      b.disabled = true;
      try {
        await save(new FormData(e.target));
      } catch (err) {
        error(err);
      } finally {
        b.disabled = false;
      }
    };
  dlg.showModal();
}
async function copyValue(input, button) {
  try {
    await navigator.clipboard.writeText(input.value);
    button.textContent = "Скопировано";
  } catch {
    input.focus();
    input.select();
    button.textContent = "Нажмите Ctrl+C";
  }
}
async function exportModal(id) {
  const a = data.apps.find((x) => x.id === id);
  const options = a.status === "active" ? JSON.parse(current().profiles) : [];
  modal(
    "QR и ссылки",
    `<label>Что передать<select id="variant"><option value="subscription">Подписка · HTTPS</option>${options.map((k) => `<option value="${k}">${esc(data.names[k])} · ${["tls", "reality"].includes(k) ? "VLESS" : "JSON"}</option>`).join("")}</select></label>
 <div id="result" aria-live="polite"></div><p id="notice"></p>`,
  );
  const sel = $("#variant"),
    out = $("#result");
  let n = 0;
  sel.onchange = async () => {
    const version = ++n,
      profile = sel.value;
    out.textContent = "Подготовка…";
    $("#notice").textContent =
      profile === "subscription"
        ? "Персональная ссылка. Не публикуйте её и QR-код."
        : "Прямой профиль содержит рабочий ключ. Он не проверяет HWID при импорте. Для JSON используйте совместимый клиент.";
    try {
      const { value, qr } = await api({ op: "export", id, profile });
      if (version !== n || !out.isConnected) return;
      const ext =
        profile === "subscription" || value.startsWith("vless:")
          ? "txt"
          : "json";
      out.innerHTML = `<img class="exportqr" alt="QR для импорта" src="data:image/svg+xml;base64,${qr}"><textarea aria-label="Данные импорта" id="value" readonly rows="2"></textarea><div class="actions"><button type="button" id="copy">Копировать</button><button type="button" id="save">Сохранить .${ext}</button><button type="button" id="svg">Сохранить QR</button></div>`;
      $("#value").value = value;
      const picture = out.querySelector("img");
      picture.title = "Нажмите для увеличения";
      picture.onclick = () => picture.classList.toggle("large");
      $("#copy").onclick = (e) => copyValue($("#value"), e.currentTarget);
      function save(blob, extension) {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "FreeNet-" + profile + "." + extension;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }
      $("#save").onclick = () =>
        save(new Blob([value], { type: "text/plain" }), ext);
      $("#svg").onclick = () =>
        save(
          new Blob(
            [
              atob(qr).replace(
                "<path ",
                '<rect width="100%" height="100%" fill="white"/><path ',
              ),
            ],
            { type: "image/svg+xml" },
          ),
          "svg",
        );
    } catch (e) {
      if (version === n) out.textContent = e.message;
    }
  };
  await sel.onchange();
}
async function action(op, id) {
  if (op === "export") return exportModal(id);
  if (op === "select") {
    selected = id;
    return draw();
  }
  const send = async (fields) => {
    const r = await api({ op, id, ...fields });
    dlg.close();
    await refresh();
    return r;
  };
  if (["edit", "create"].includes(op)) {
    const a =
      op === "edit"
        ? current()
        : {
            title: "Валентикас Вепене",
            quota: 203e9,
            slots: 1,
            note: data.default,
            profiles: JSON.stringify(Object.keys(data.names)),
          };
    return modal(
      "Свойства подписки",
      `${a.id ? "" : '<label>Имя в ссылке<input name="name" required maxlength="40" placeholder="пилот"></label>'}
 <label>Название<input name="title" required value="${esc(a.title)}" maxlength="80"></label>
 <label>Трафик, ГБ<input type="number" name="quota" min="1" max="100000" value="${a.quota / 1e9}" required></label>
 <label>Устройства<input type="number" name="slots" min="1" max="100" required value="${a.slots}"></label>
 <label>Объявление<textarea rows="3" name="note" maxlength="500">${esc(a.note)}</textarea></label>
 <fieldset><legend>Профили · полный список в JSON</legend>${Object.entries(
   data.names,
 )
   .map(
     ([k, n]) =>
       `<label><input type="checkbox" name="profiles" value="${k}" ${JSON.parse(a.profiles).includes(k) ? "checked" : ""}>${esc(n)}</label>`,
   )
   .join("")}</fieldset>`,
      async (f) => {
        await send({
          ...Object.fromEntries(f),
          id: a.id || 0,
          profiles: f.getAll("profiles"),
        });
        selected = a.id || data.subs.at(-1).id;
        draw();
      },
    );
  }
  if (op === "device")
    return modal(
      "Новое устройство",
      '<label>Имя устройства<input name="name" placeholder="Телефон" required maxlength="40"></label>',
      (f) => send(Object.fromEntries(f)),
    );
  if (op === "invite")
    return modal(
      "Привязать приложение",
      `<label>Формат<select name="fmt"><option value="base64">v2RayTun · Base64 / VLESS</option><option value="raw">Открытый список VLESS</option><option value="json">Xray JSON · все профили</option></select></label><p>Списки VLESS содержат только обычные подключения. Поддержка JSON зависит от клиента.</p><label><input name="strict" type="checkbox" checked> Требовать HWID</label><small>Без HWID любой обладатель ссылки сможет получать профили. Не делитесь ей.</small>`,
      async (f) => {
        if (!f.has("strict") && !confirm("Разрешить доступ только по токену?"))
          return;
        const r = await send({ fmt: f.get("fmt"), strict: f.has("strict") });
        modal(
          "Приглашение на 5 минут",
          `<img alt="QR подписки" src="data:image/svg+xml;base64,${r.qr}"><input id="url" readonly value="${esc(r.url)}"><button type="button" id="copy">Копировать</button><p>Сохраните ссылку. Первый запрос вернёт 403 до подтверждения. Затем повторите импорт.</p><div id="waiting" role="status" class="paper">Ожидание приложения…</div>`,
        );
        const waiting = $("#waiting");
        async function watch() {
          if (!dlg.open || !waiting.isConnected) return;
          try {
            const next = await api();
            if (!dlg.open || !waiting.isConnected) return;
            const a = next.apps.find((x) => x.id === r.appId);
            data = next;
            draw();
            if (
              !a ||
              (a.status !== "active" && a.deadline <= Date.now() / 1000)
            ) {
              waiting.textContent = "Приглашение истекло или отозвано";
              return;
            }
            if (a.status === "pending") {
              waiting.textContent =
                "Заявка · " +
                (a.model || "Модель не указана") +
                " · " +
                a.ua +
                "\nСверьте заявку с владельцем. ";
              const approve = document.createElement("button");
              approve.textContent = "Подтвердить приложение";
              approve.type = "button";
              approve.onclick = async () => {
                approve.disabled = true;
                try {
                  await api({ op: "approve", id: a.id });
                  waiting.textContent =
                    "Подтверждено. Повторите импорт на устройстве.";
                  await refresh();
                } catch (e) {
                  error(e);
                  approve.disabled = false;
                }
              };
              waiting.append(approve);
              return;
            }
            if (a.status === "active") {
              waiting.textContent = "Подтверждено";
              return;
            }
            const remaining = Math.ceil(a.deadline - Date.now() / 1000);
            waiting.textContent =
              "Ожидание приложения · " +
              Math.floor(remaining / 60) +
              ":" +
              String(remaining % 60).padStart(2, "0");
          } catch {
            waiting.textContent = "Проверяю связь с панелью…";
          }
          setTimeout(watch, 2000);
        }
        watch();
        $("#copy").onclick = async (e) => {
          await copyValue($("#url"), e.currentTarget);
        };
      },
    );
  if (
    confirm(
      {
        approve: "Вы проверили заявку у владельца устройства?",
        renew: "Продлить на календарный месяц с сохранением расхода?",
        toggle: "Изменить состояние подписки?",
        reset: "Обнулить счётчики трафика?",
        revoke: "Отозвать ключ приложения?",
        remove: "Удалить устройство и все его ключи?",
      }[op],
    )
  )
    await send({});
}
$("#auth").onsubmit = (e) => {
  e.preventDefault();
  key = $("#auth input").value.trim();
  $("#auth input").value = "";
  refresh().catch(error);
};
$("#exit").onclick = () => location.reload();
$("#add").onclick = () => action("create", 0);
$("#refresh").onclick = () => refresh().catch(error);
$("#logs").onclick = () =>
  modal("Журнал", `<div class="paper">${journal(80)}</div>`);
$("#about").onclick = () =>
  modal(
    "Валентикас Вепене 98",
    "<p>Создайте подписку, добавьте телефон и выдайте приглашение каждому приложению. Для второго приложения на том же телефоне выберите «＋ Приложение» в его карточке.</p><p>Проверяйте заявки лично. Данные модели сообщает клиент. Обновление профиля сохраняет срок и расход. Время указано для Алматы.</p>",
  );
$("#close").onclick = () => dlg.close();
dlg.onclose = () => {
  if (!dlg.open) $("#modal").replaceChildren();
};
document.addEventListener("click", (e) => {
  if (e.target.dataset.op)
    action(e.target.dataset.op, Number(e.target.dataset.id)).catch(error);
});
