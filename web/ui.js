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
// Pixel paths on a 16 x 16 grid. All shapes and colours are local.
const shapes = {
  pc: "k1 1H15V11H10V12H15V16H0V12H5V11H1Z s2 2H14V10H2Z w2 2H14V3H3V10H2Z n3 3H13V9H3Z c4 4H12V8H4Z t4 7H8V5H12V8H4Z s1 13H14V15H1Z k9 13H13V14H9Z g2 13H4V14H2Z",
  folder:
    "k0 3H2V2H7V3H8V4H15V6H16V10H15V13H14V15H0Z o1 4H3V3H6V4H7V5H14V6H3V8H2V12H1Z y3 9H4V7H15V9H14V12H13V14H2V12H3Z w4 7H15V8H4Z",
  book: "k1 4H3V3H5V2H7V1H14V13H12V14H10V15H4V14H1Z w2 4H8V3H11V2H8V3H5V4H3V5H2Z b2 6H5V7H9V15H5V13H2Z n10 6H12V5H13V12H11V13H10Z c3 6H4V13H3Z w5 8H8V10H5Z",
  mail: "k0 5H3V3H6V1H10V3H13V5H16V15H0Z o1 6H15V14H1Z w2 2H14V10H2Z n4 4H12V5H4Z n4 6H10V7H4Z y1 7L8 12L15 7V14H1Z k1 7L8 11L15 7V8L8 12L1 8Z",
  person:
    "k5 1H11V2H12V7H11V9H13V10H15V15H1V10H3V9H5V7H4V2H5Z o5 3H11V7H10V9H6V7H5Z y6 3H10V7H6Z b2 11H4V10H12V11H14V14H2Z c3 11H6V12H4V14H3Z w6 10H10L8 13Z",
  key: "k8 1H14V2H15V8H14V9H9V11H7V13H5V15H0V11H2V9H4V7H6V3H8Z y8 2H13V3H14V7H13V8H8V10H6V12H4V14H1V12H3V10H5V8H7V4H8Z o1 13L8 6V8L2 14Z k10 3H13V6H10Z w8 3H9V6H8Z",
  phone:
    "k4 0H12V1H13V15H12V16H4V15H3V1H4Z s4 1H12V15H4Z n5 2H11V10H5Z c6 3H10V9H6Z k5 11H11V12H5Z k6 13H10V14H6Z",
  page: "k2 0H10L14 4V16H2Z w3 1H9V5H13V15H3Z s10 2L12 4H10Z n4 6H12V7H4Z n4 9H11V10H4Z n4 12H10V13H4Z",
  plus: "k8 6H13V9H16V14H13V16H8V14H5V9H8Z g9 7H12V10H15V13H12V15H9V13H6V10H9Z",
  cross:
    "k1 4L4 1L8 5L12 1L15 4L11 8L15 12L12 15L8 11L4 15L1 12L5 8Z r2 4L4 2L8 6L12 2L14 4L10 8L14 12L12 14L8 10L4 14L2 12L6 8Z",
  refresh:
    "n1 1L4 4L7 1H12L15 4V7H12V5L11 4H8L6 6L8 8H1Z t15 15L12 12L9 15H4L1 12V9H4V11L5 12H8L10 10L8 8H15Z",
  help: "n4 0H12V2H14V4H16V12H14V14H12V16H4V14H2V12H0V4H2V2H4Z b4 1H11L15 5V10L11 14H5L1 10V5Z w4 4H5V3H11V4H12V7L9 10H7V8L10 6V5H6V7H4Z w7 11H9V13H7Z",
  up: "g8 1L15 8H10V14H6V8H1Z",
  ok: "g0 8L3 6L6 10L13 1L16 3L6 15Z",
  qr: "k0 0H7V7H0Z k9 0H16V7H9Z k0 9H7V16H0Z w1 1H6V6H1Z w10 1H15V6H10Z w1 10H6V15H1Z k2 2H5V5H2Z k11 2H14V5H11Z k2 11H5V14H2Z k9 9H12V12H15V15H13V14H10V16H9Z",
  flag: "k1 4L8 1L15 3V14L8 12L1 15Z r2 5L7 3V7L2 9Z g8 3L14 4V8L8 7Z b2 10L7 8V11L2 13Z y8 8L14 9V12L8 11Z",
  edit: "k1 11L11 1H13L15 3V5L5 15H1Z y2 12L10 4L12 6L4 14Z r11 3L12 2L14 4L13 5Z",
};
shapes.create = shapes.page + " " + shapes.plus;
const palette = {
  k: "#111",
  w: "#fff",
  s: "#bcbcbc",
  c: "#0ff",
  t: "#008080",
  g: "#008000",
  n: "navy",
  o: "#cc7b00",
  y: "#ffed55",
  b: "blue",
  r: "red",
};
function icon(name) {
  const key =
    {
      select: "person",
      monitor: "pc",
      logs: "book",
      about: "help",
      home: "folder",
      add: "create",
      inbox: "mail",
      approve: "ok",
      pair: "phone",
      invite: "create",
      renew: "refresh",
      revoke: "cross",
      remove: "cross",
      exit: "cross",
      reset: "refresh",
      toggle: "key",
      rename_device: "edit",
      export: "qr",
    }[name] || name;
  return (
    '<svg aria-hidden="true" viewBox="0 0 16 16" shape-rendering="crispEdges">' +
    (shapes[key] || shapes.page)
      .split(/ (?=[a-z])/)
      .map(
        (d) => '<path fill="' + palette[d[0]] + '" d="M' + d.slice(1) + '"/>',
      )
      .join("") +
    "</svg>"
  );
}
document
  .querySelectorAll("[data-icon]")
  .forEach((i) =>
    i.replaceWith(
      document.createRange().createContextualFragment(icon(i.dataset.icon)),
    ),
  );

const btn = (op, text, id = 0, sel = false, glyph = op) =>
  `<button type="button" data-op="${op}" data-id="${id}" class="${sel ? "sel" : ""}">${icon(glyph)}${esc(text)}</button>`;
const status = (s) =>
  !s.enabled
    ? "Приостановлена"
    : s.until <= Date.now() / 1000
      ? "Истекла"
      : s.up + s.down >= s.quota
        ? "Лимит исчерпан"
        : "Активна";
const GiB = 1024 ** 3;
const gibValue = (bytes) => Number((bytes / GiB).toFixed(3));
function almatyTime(t) {
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Almaty",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(t * 1000));
  const v = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return v.year + "-" + v.month + "-" + v.day + "T" + v.hour + ":" + v.minute;
}
const used = (s) =>
  ((s.up + s.down) / GiB).toFixed(2) + " / " + gibValue(s.quota) + " ГиБ";
const current = () => data.subs.find((s) => s.id === selected);
const pendingApps = () =>
  data.apps.filter(
    (a) => a.status === "pending" && a.deadline > Date.now() / 1000,
  );
function draw() {
  const s = current(),
    list = data.subs,
    pending = pendingApps();
  $("#tree").innerHTML =
    btn("select", "Все подписки", 0, !s, "folder") +
    "<div>" +
    list.map((a) => btn("select", a.alias || a.name, a.id, a === s)).join("") +
    "</div>";
  $("#inbox span").textContent = "Заявки (" + pending.length + ")";
  $("#path").textContent =
    "FreeNet 98 \\ Подписки" + (s ? " \\ " + (s.alias || s.name) : "");
  $("#online").innerHTML =
    icon(data.ready ? "ok" : "cross") +
    (data.ready ? "Xray работает" : "Выдача отключена");
  $("#count").textContent =
    "Подписок " + list.length + " / Устройств " + data.devices.length;
  $("#clock").textContent = "Алматы " + date(Date.now() / 1000);
  const view = $("#view");
  const heading = (ico, title, sub) =>
    `<div class="heading">${icon(ico)}<div><h2>${esc(title)}</h2>${esc(sub)}</div></div>`;
  if (!s) {
    view.innerHTML =
      heading(
        "folder",
        "Подписки",
        "Активных " +
          list.filter((a) => status(a) === "Активна").length +
          " из " +
          list.length,
      ) +
      (pending.length
        ? `<p><button data-call="inbox">${icon("mail")} Ожидают подтверждения (${pending.length})</button></p>`
        : "") +
      (list.length
        ? `<div class="paper"><table><thead><tr><th>Имя</th><th>Трафик</th><th>До (Алматы)</th><th>Состояние</th></tr></thead><tbody>${list.map((a) => `<tr><td>${btn("select", a.alias || a.name, a.id)}</td><td>${used(a)}</td><td>${date(a.until)}</td><td>${status(a)}</td></tr>`).join("")}</tbody></table></div>`
        : `<fieldset><legend>Первый запуск</legend><p>Новая подписка включает 203 ГиБ на месяц и одно устройство.</p>${btn("create", "Создать подписку…")}</fieldset>`) +
      `<h3>${icon("book")} Последние события</h3><div class="paper">${journal(6)}</div>`;
    return;
  }
  const ds = data.devices.filter((d) => d.sid === s.id);
  view.innerHTML =
    heading(
      "person",
      s.alias || s.name,
      status(s) + " до " + date(s.until) + " (Алматы)",
    ) +
    `<div class="actions">${btn("edit", "Свойства")}${btn("renew", "+1 месяц", s.id)}${btn("toggle", s.enabled ? "Остановить" : "Включить", s.id)}${btn("reset", "Сбросить расход", s.id)}</div>
<fieldset><legend>Общий трафик подписки</legend><div class="meter"><progress value="${s.up + s.down}" max="${s.quota}"></progress><b>${used(s)}</b></div></fieldset>
<h3>${icon("phone")} Устройства (${ds.length} из ${s.slots})</h3>
${ds
  .map(
    (d) => `<fieldset><legend>${esc(d.name)}</legend>
${data.apps
  .filter((a) => a.did === d.id)
  .map((a) => {
    if (a.status === "quarantined")
      return `<div class="paper"><b>Ссылка заблокирована</b><small>${esc(a.ua)}</small>Ссылку открыл автоматический сервис. Отзовите её и выберите «Ещё приложение» для этого устройства.<div class="actions">${btn("revoke", "Отозвать", a.id)}</div></div>`;
    const live = a.status === "active",
      valid = live || a.deadline > Date.now() / 1000;
    return `<div class="paper"><div class="app">${icon(live ? "ok" : "mail")}<b>${esc(a.model || a.ua || "Ожидание клиента")}</b> ${esc(a.model ? a.ua : "")}<code>${esc(a.fmt)}</code></div>${live ? "Обновлено " + date(a.seen) : !valid ? "Срок приглашения истёк" : (a.status === "pending" ? "Заявка" : "Приглашение") + " до " + date(a.deadline)} <small>${a.strict === 2 ? (a.status === "new" ? "Авто" : "Требуется согласие без HWID") : a.strict ? "HWID" : "Только токен"}</small><div class="actions">${valid && !live && a.status === "pending" ? btn("approve", "Подтвердить", a.id) : ""}${valid ? btn("export", "QR и ссылки", a.id) : ""}${btn("format", "Формат", a.id)}${btn("revoke", "Отозвать", a.id)}</div></div>`;
  })
  .join("")}
<div class="actions">${btn("invite", "Ещё приложение", d.id)}${btn("rename_device", "Переименовать", d.id)}${btn("remove", "Удалить устройство", d.id)}</div></fieldset>`,
  )
  .join("")}
${ds.length < s.slots ? btn("pair", "Добавить устройство и QR", s.id) : ""}
<h3>${icon("pc")} В приложении</h3><div class="paper card"><img class="avatar" src="/vepene.png" alt=""><div><b>${esc(s.title)}</b><p>${esc(s.note)}</p>${JSON.parse(
      s.profiles,
    )
      .map((k) => esc(data.names[k]))
      .join("\n")}</div></div>`;
}

const ops = {
  create: "Создание",
  edit: "Изменение",
  rename_device: "Переименование устройства",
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
  for (const id of ["desk", "bar", "min", "max", "desktop"])
    $("#" + id).hidden = false;
}
function modal(title, body, save) {
  $("#modal").innerHTML =
    `<h2>${icon("folder")}${esc(title)}</h2><form>${body}<p class="err" role="alert"></p>${save ? "<button>Сохранить</button>" : ""}</form>`;
  if (save)
    $("#modal form").onsubmit = async (e) => {
      e.preventDefault();
      const b =
        e.submitter || e.target.querySelector("button:not([type=button])");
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
    `<label>Что передать<select id="variant"><option value="subscription">Подписка (HTTPS)</option>${options.map((k) => `<option value="${k}">${esc(data.names[k])} (${["tls", "reality"].includes(k) ? "VLESS" : "JSON"})</option>`).join("")}</select></label>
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
        : "Копия профиля работает без проверки HWID и расходует общую квоту подписки. Отзыв приложения отключит и его копии после синхронизации.";
    try {
      const { value, qr } = await api({ op: "export", id, profile });
      if (version !== n || !out.isConnected) return;
      const ext =
        profile === "subscription" || value.startsWith("vless:")
          ? "txt"
          : "json";
      out.innerHTML = `<img class="exportqr" alt="QR для импорта" src="data:image/svg+xml;base64,${qr}"><textarea aria-label="Данные импорта" id="value" readonly rows="2"></textarea><div class="actions"><button type="button" id="copy">Копировать</button><button type="button" id="save">Сохранить .${ext}</button><button type="button" id="svg">Сохранить QR</button></div>`;
      $("#value").value = profile === "subscription" ? decodeURI(value) : value;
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
const noHwid =
  "Сверили заявку с владельцем? Без HWID любой обладатель этой ссылки получит конфиги. Разрешить доступ по ссылке?";
async function action(op, id) {
  if (op === "export") return exportModal(id);
  if (op === "select") {
    selected = id;
    $("#view").scrollTop = 0;
    return draw();
  }
  const send = async (fields) => {
    const r = await api({ op, id, ...fields });
    dlg.close();
    await refresh();
    return r;
  };
  if (op === "approve" && data.apps.find((a) => a.id === id)?.strict === 2) {
    if (confirm(noHwid)) await send({ allowToken: true });
    return;
  }
  if (op === "rename_device") {
    const d = data.devices.find((x) => x.id === id);
    return modal(
      "Имя устройства",
      `<input aria-label="Имя устройства" name="name" maxlength="40" value="${esc(d.name)}" required>`,
      (f) => send({ name: f.get("name") }),
    );
  }
  if (["edit", "create"].includes(op)) {
    const a =
      op === "edit"
        ? current()
        : {
            title: "Валентикас Вепене",
            quota: 203 * GiB,
            slots: 1,
            note: data.default,
            profiles: JSON.stringify(Object.keys(data.names)),
            refresh: 1,
            up: 0,
            down: 0,
          };
    const expires = a.id ? almatyTime(a.until) : "";
    modal(
      a.id ? "Изменить подписку" : "Новая подписка",
      `
    <div id="settings">
    <fieldset><legend>Владелец и доступ</legend>
    ${a.id ? `<small>Ссылка /freenet/${esc(a.name)}/… и QR сохранятся</small><label>Имя в панели<input name="alias" maxlength="60" placeholder="${esc(a.name)}" value="${esc(a.alias)}"></label>` : '<label>Имя в ссылке<input name="name" required maxlength="40" placeholder="минер"></label>'}
    <label>Лимит, ГиБ<input type="number" name="quota" min="0.001" step="0.001" max="100000" required value="${gibValue(a.quota)}"></label>
    <div class="actions">${[1, 10, 50, 100].map((n) => `<button type="button" data-extra="${n}">+${n}</button>`).join("")}</div>
    <output id="balance"></output>
    <label>Устройства<input type="number" name="slots" min="1" max="100" required value="${a.slots}"></label>
    <label>Окончание (Алматы)<input type="datetime-local" name="expires" min="2000-01-01T00:00" max="2099-12-31T23:59" value="${expires}" ${a.id ? "required" : ""}></label>
    ${a.id ? '<label>Добавить дней к сроку<input type="number" name="days" min="0" max="3650" value="0" required></label><div class="actions"><button type="button" data-days="7">+7 дней</button><button type="button" data-days="30">+30 дней</button><button type="button" data-days="90">+90 дней</button></div><output id="newend"></output>' : "<small>Без даты срок составит один месяц.</small>"}
    </fieldset>
    <div><fieldset><legend>В приложении</legend>
    <label>Название<input name="title" required value="${esc(a.title)}" maxlength="80"></label>
    <label>Объявление<textarea rows="3" name="note" maxlength="500">${esc(a.note)}</textarea></label>
    <label>Обновление, ч<input type="number" name="refresh" min="1" max="168" required value="${a.refresh}"></label>
    </fieldset>
    <fieldset><legend>Профили</legend>${Object.entries(data.names)
      .map(
        ([k, n]) =>
          `<label><input type="checkbox" name="profiles" value="${k}" ${JSON.parse(a.profiles).includes(k) ? "checked" : ""}>${esc(n)}</label>`,
      )
      .join(
        "",
      )}<small>Весь список доступен в JSON. Base64 и Raw передают только обычные VLESS.</small></fieldset></div></div>`,
      async (f) => {
        const fields = Object.fromEntries(f);
        if (fields.expires === expires) delete fields.expires;
        if (
          a.id &&
          Number(fields.quota) * GiB <= a.up + a.down &&
          !confirm("Лимит исчерпан. Доступ будет остановлен. Сохранить?")
        )
          return;
        const result = await send({
          ...fields,
          id: a.id || 0,
          profiles: f.getAll("profiles"),
        });
        selected = result.id;
        draw();
      },
    );
    const fields = $("#modal form").elements;
    function update() {
      const remaining = Number(fields.quota.value) - (a.up + a.down) / GiB;
      $("#balance").textContent =
        "Расход " +
        ((a.up + a.down) / GiB).toFixed(2) +
        " ГиБ. " +
        (remaining <= 0
          ? "Лимит исчерпан"
          : "Осталось " + remaining.toFixed(3) + " ГиБ");
      if (a.id) {
        const t = Date.parse(fields.expires.value + ":00+05:00") / 1000;
        const days = Number(fields.days.value);
        $("#newend").textContent = Number.isFinite(t)
          ? "Итог " +
            date(days ? Math.max(t, Date.now() / 1000) + days * 86400 : t)
          : "";
      }
    }
    $("#settings").oninput = update;
    $("#settings").onclick = (e) => {
      const { extra, days } = e.target.dataset;
      if (extra)
        fields.quota.value = Number(
          (Number(fields.quota.value) + Number(extra)).toFixed(3),
        );
      if (days) fields.days.value = Number(fields.days.value) + Number(days);
      update();
    };
    update();
    return;
  }
  const names = current() ? JSON.parse(current().profiles) : [];
  const plain = names.filter((n) => n === "tls" || n === "reality").length;
  const formatField = `<label>Формат подписки<select name="fmt"><option value="auto" ${plain ? "" : "disabled"}>Авто (Forkray, v2rayNG, v2RayTun, INCY)</option><option value="json">Xray JSON (${names.length} из ${names.length})</option><option value="base64" ${plain ? "" : "disabled"}>Base64 (${plain} из ${names.length})</option><option value="raw" ${plain ? "" : "disabled"}>Raw (${plain} из ${names.length})</option></select></label><small>Авто выбирает Base64 для Forkray, v2rayNG и неизвестных клиентов, JSON для v2RayTun, INCY и Happ. JSON включает раздельные маршруты и автовыбор, если они разрешены. Если клиент не принимает JSON, выберите Base64 с обычными VLESS-ссылками.</small>`;
  if (op === "format") {
    modal(
      "Изменить формат",
      formatField +
        "<p>После сохранения обновите подписку в приложении. Ссылка и привязка сохранятся.</p>",
      (f) => send({ fmt: f.get("fmt") }),
    );
    $("#modal select").value = data.apps.find((a) => a.id === id).fmt;
    return;
  }
  if (op === "pair" || op === "invite") {
    const taken = new Set(
      data.devices.filter((d) => d.sid === selected).map((d) => d.name),
    );
    let name = "Телефон";
    for (let i = 2; taken.has(name); i++) name = "Телефон-" + i;
    modal(
      op === "pair" ? "Добавить устройство" : "Ещё приложение на устройстве",
      `${op === "pair" ? `<label>Устройство<input name="name" value="${name}" required maxlength="40"></label>` : ""}${formatField}<label>Проверка устройства<select name="strict"><option value="auto">Авто (согласовать отсутствие HWID)</option><option value="required">Только с HWID</option></select></label><small>Когда приложение не сообщает HWID, выдача по ссылке потребует отдельного согласия.</small>`,
      async (f) => {
        const r = await send({
          name: f.get("name"),
          fmt: f.get("fmt"),
          strict: f.get("strict") === "required" ? true : "auto",
        });
        modal(
          "Приглашение на сутки",
          `<img alt="QR подписки" src="data:image/svg+xml;base64,${r.qr}"><input id="url" readonly value="${esc(decodeURI(r.url))}"><button type="button" id="copy">Копировать</button><p>Добавьте ссылку как подписку. Дождитесь заявки и сверьте устройство. После подтверждения обновите подписку в приложении.</p><div id="waiting" role="status" class="paper">Ожидание приложения…</div>`,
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
            if (a?.status === "quarantined") {
              waiting.textContent = "Ссылка раскрыта автоматическому сервису. Отзовите её и создайте новое приглашение.";
              return;
            }
            if (a.status === "pending") {
              waiting.textContent =
                "Заявка\n" +
                (a.model || "Модель не указана") +
                "\n" +
                a.ua +
                "\nСверьте заявку с владельцем. ";
              const approve = document.createElement("button");
              if (a.strict === 2)
                waiting.textContent +=
                  "Клиент не передал HWID. Любой обладатель ссылки сможет получить профили. ";
              approve.textContent =
                a.strict === 2
                  ? "Разрешить без HWID"
                  : "Подтвердить приложение";
              approve.type = "button";
              approve.onclick = async () => {
                if (a.strict === 2 && !confirm(noHwid)) return;
                approve.disabled = true;
                try {
                  await api({
                    op: "approve",
                    id: a.id,
                    allowToken: a.strict === 2,
                  });
                  waiting.textContent =
                    "Подтверждено. Обновите подписку в приложении.";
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
              "Ожидание приложения " +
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
    if (!plain) $("#modal select").value = "json";
    $("#modal form button").textContent = "Показать QR и ссылку";
    return;
  }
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
$("#logs").onclick = openJournal;
$("#about").onclick = () =>
  modal(
    "Валентикас Вепене 98",
    "<p>Создайте подписку, нажмите «Устройство и QR» и покажите код владельцу. Для второго приложения на том же телефоне выберите «Ещё приложение» в его карточке.</p><p>Проверяйте заявки лично. Данные модели сообщает клиент. Обновление профиля сохраняет срок и расход. Время указано для Алматы.</p>",
  );
$("#close").onclick = () => dlg.close();
dlg.onclose = () => {
  if (!dlg.open) $("#modal").replaceChildren();
};
const main = $("main"),
  popup = $("#popup");
const labels = {
  home: "Подписки",
  add: "Создать подписку",
  inbox: "Заявки",
  monitor: "Монитор сети",
  logs: "Журнал",
  refresh: "Обновить",
  about: "Справка",
  exit: "Завершить сеанс",
};
const shortcut = (k) =>
  `<button data-call="${k}">${icon(k)}${labels[k]}</button>`;
$("#desktop").innerHTML = ["home", "inbox", "monitor", "logs", "about"]
  .map(shortcut)
  .join("");
const menus = {
  Файл: ["add", "exit"],
  Вид: ["home", "refresh"],
  Сервис: ["inbox", "monitor", "logs"],
  Справка: ["about"],
};
$("#menus").innerHTML = Object.keys(menus)
  .map((k) => `<button data-menu="${k}">${k}</button>`)
  .join("");
function clock() {
  $("#tray time").textContent = new Date().toLocaleTimeString("ru", {
    hour: "2-digit",
    minute: "2-digit",
  });
}
clock();
setInterval(clock, 15000);
$("#home").onclick = $("#up").onclick = () => action("select", 0);
$("#inbox").onclick = async () => {
  try {
    await refresh();
    const rows = pendingApps();
    modal(
      "Заявки на подключение",
      rows.length
        ? rows
            .map((a) => {
              const d = data.devices.find((d) => d.id === a.did),
                s = data.subs.find((s) => s.id === d.sid);
              return `<fieldset><legend>${esc(s.alias || s.name)} / ${esc(d.name)}</legend><b>${esc(a.model || "Модель не указана")}</b><p>${esc(a.ua)} <small>${a.strict === 2 ? "Без HWID" : "HWID"}</small></p>До ${date(a.deadline)}<div class="actions">${btn("approve", "Подтвердить", a.id)}${btn("revoke", "Отклонить", a.id)}</div></fieldset>`;
            })
            .join("")
        : "<p>Новых заявок нет.</p>",
    );
  } catch (e) {
    error(e);
  }
};
$("#min").onclick = () => (main.hidden = true);
$("#task").onclick = () => (main.hidden = !main.hidden);
$("#max").onclick = () =>
  ($("#max").title = main.classList.toggle("full")
    ? "Восстановить"
    : "Развернуть");
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") popup.hidden = true;
});
document.addEventListener("click", (e) => {
  const target = e.target.closest("button"),
    open = popup.hidden;
  popup.hidden = true;
  if (!target || !data) return;
  const { menu, call, op, id } = target.dataset;
  if (menu || target.id === "start") {
    const name = menu || "Пуск";
    if (!open && popup.dataset.name === name) return;
    popup.dataset.name = name;
    popup.innerHTML = (menu ? menus[menu] : Object.keys(labels))
      .map(shortcut)
      .join("");
    const r = target.getBoundingClientRect();
    popup.hidden = false;
    popup.style.left =
      Math.max(0, Math.min(innerWidth - popup.offsetWidth, r.left)) + "px";
    popup.style.top = (menu ? r.bottom : r.top - popup.offsetHeight) + "px";
  } else if (call) {
    main.hidden = false;
    $("#" + call).click();
  } else if (op) {
    target.disabled = true;
    action(op, Number(id))
      .catch(error)
      .finally(() => (target.disabled = false));
  }
});

function deviceReport(a, ready) {
  if (!a) return "Нет зарегистрированных приложений.";
  const now = Date.now() / 1000;
  const advice = !a.enabled
    ? "Подписка остановлена. Проверьте её состояние."
    : a.until <= now
      ? "Срок истёк. Проверьте дату продления."
      : a.exhausted
        ? "Квота исчерпана. Проверьте лимит."
        : a.status !== "active" && a.deadline <= now
          ? "Приглашение истекло. Потребуется новая ссылка."
          : a.status === "new"
            ? "Заявки нет. Проверьте, добавлена ли полная ссылка в VPN-клиент."
            : a.status === "pending"
              ? "Заявка ожидает подтверждения. Сверьте устройство в разделе «Заявки»."
              : !ready
                ? "FreeNet не готов к выдаче. Проверьте связь с Xray."
                : a.mismatch > a.sent
                  ? "Последняя проверка HWID не прошла. Сверьте приложение с владельцем."
                  : a.traffic && a.traffic >= a.sent
                    ? "Xray зафиксировал передачу данных по ключу приложения."
                    : !a.sent
                      ? "Выдача профилей пока не зафиксирована. Обновите подписку или повторите импорт той же ссылки."
                      : "Сервер сформировал профили. Если список пуст, проверьте формат импорта и журнал клиента.";
  return `<b>${esc(a.owner)} / ${esc(a.device)}</b> (${esc(a.fmt)}, ${a.strict === 1 ? "HWID" : a.strict === 2 ? "Авто" : "Только токен"})<p>${advice}</p><small>Последняя выдача профилей: ${a.sent ? date(a.sent) : "нет данных"}. Ошибка HWID: ${a.mismatch ? date(a.mismatch) : "не зафиксирована"}. Последний трафик Xray: ${a.traffic ? date(a.traffic) : "нет данных"}. Учёт ведётся с установки диагностики.</small>`;
}
$("#monitor").onclick = () => {
  modal(
    "Монитор сети",
    `<div id="network"><div class="actions"><select aria-label="Период" id="duration"><option value="1">24 часа</option><option value="7">7 дней</option><option value="30">30 дней</option></select><button type="button" id="probe">${icon("refresh")}Проверить сейчас</button><span id="checktime" role="status"></span></div>
 <div id="overview">Чтение истории…</div><div id="series"></div>
 <fieldset><legend>Диагностика приложения</legend><select id="clientcheck" aria-label="Приложение"></select><div class="paper" id="diagnosis"></div></fieldset></div>`,
  );
  const root = $("#network"),
    duration = $("#duration"),
    run = $("#probe"),
    client = $("#clientcheck");
  let poll,
    chosen = "",
    serial = 0;
  async function load(runNow = false) {
    clearTimeout(poll);
    const ticket = ++serial;
    run.disabled = true;
    try {
      const r = await api({
        op: "monitor",
        days: Number(duration.value),
        run: runNow,
      });
      if (ticket !== serial || !root.isConnected || !dlg.open) return;
      const zones = {
        RU: "Россия",
        KZ: "Казахстан",
        DE: "Германия",
        local: "Сервер",
      };
      const kinds = {
        https: "HTTPS " + r.ports[0],
        tcp: "TCP " + r.ports[1],
        cert: "Сертификат",
        dns: "DNS",
        engine: "Xray",
      };
      const ms = (x) => (x == null ? "" : Math.round(x) + " мс");
      const key = (row) => row.zone + row.kind;
      const time = Date.now() / 1000;
      const state = (a) =>
        a.ok == null ? "Нет данных" : a.ok ? "Доступно" : "Ошибка";
      const stale = r.last && time - r.last > 1050;
      run.disabled = !r.enabled || r.running || time - r.last < 60;
      $("#checktime").textContent = !r.enabled
        ? "Демонстрационный режим"
        : r.running
          ? "Идёт проверка…"
          : r.last
            ? (stale ? "Данные устарели. " : "") +
              "Замер " +
              date(r.last) +
              " / Следующий " +
              date(r.next)
            : "Ожидание замера";
      const rows = r.rows.sort(
        (a, b) =>
          Object.keys(zones).indexOf(a.zone) -
          Object.keys(zones).indexOf(b.zone),
      );
      function graph(row) {
        return `<span class="timeline">${Array.from({ length: 24 }, (_, i) => {
          const b = row.buckets.find((x) => x.slot === i),
            color = !b
              ? "gap"
              : !b.n
                ? "unknown"
                : b.passed === b.n && !b.missing
                  ? "good"
                  : b.passed
                    ? "mixed"
                    : "bad";
          const hint =
            date(r.since + i * Number(duration.value) * 3600) +
            (b
              ? " / Успешно " +
                (b.passed || 0) +
                " из " +
                b.n +
                ", пропущено " +
                b.missing
              : " / Замеров нет");
          return `<i class="${color}" title="${hint}"></i>`;
        }).join("")}</span>`;
      }
      $("#overview").innerHTML =
        (r.external ? "" : "<p>Внешние измерения отключены.</p>") +
        (rows.length
          ? `<div class="paper"><table><thead><tr><th>Точка</th><th>Проверка</th><th>Последняя</th><th>Среднее</th><th>Успех</th><th>История</th></tr></thead><tbody>${rows.map((row, i) => `<tr><td>${zones[row.zone]}<small>${esc(row.latest.city)}</small></td><td><button type="button" data-series="${i}">${kinds[row.kind]}</button></td><td>${icon(row.latest.ok == null ? "help" : row.latest.ok ? "ok" : "cross")} ${ms(row.latest.ms) || state(row.latest)}</td><td>${ms(row.avg)}</td><td>${row.n ? ((row.passed / row.n) * 100).toFixed(1) + "%" : "Нет данных"}</td><td>${graph(row)}</td></tr>`).join("")}</tbody></table></div>
   <small>Выберите проверку для подробностей. 24 интервала от старых к новым. Зелёный означает успех, красный сбой, жёлтый смешанные результаты, серый отсутствие данных.</small>`
          : "");
      function show(row) {
        if (!row) return;
        chosen = key(row);
        $("#overview")
          .querySelectorAll("[data-series]")
          .forEach((b, i) => b.classList.toggle("selected", rows[i] === row));
        $("#series").innerHTML =
          `<h3>${zones[row.zone]} / ${kinds[row.kind]}</h3><div class="paper readings">${row.history.map((a) => `<div>${icon(a.ok == null ? "help" : a.ok ? "ok" : "cross")} <time>${date(a.t)}</time> ${esc(a.city)} ${esc(a.detail)} <b>${ms(a.ms)}</b></div>`).join("")}</div><small>Успешно ${row.passed || 0} из ${row.n}. Пропущено ${row.missing}. Показано до 48 последних замеров. TCP проверяет ответ порта. HTTPS проверяет путь подписок без токена. Эти проверки не подтверждают обмен данными внутри VPN.</small>`;
      }
      show(rows.find((row) => key(row) === chosen) || rows[0]);
      $("#overview").onclick = (e) => {
        const b = e.target.closest("[data-series]");
        if (b) show(rows[Number(b.dataset.series)]);
      };
      const old = client.value;
      client.replaceChildren(
        ...r.delivery.map(
          (a) =>
            new Option(
              a.owner +
                " / " +
                a.device +
                " / " +
                (a.model || "Приложение") +
                " №" +
                a.id,
              a.id,
            ),
        ),
      );
      if (r.delivery.some((a) => String(a.id) === old)) client.value = old;
      client.hidden = !r.delivery.length;
      client.onchange = () =>
        ($("#diagnosis").innerHTML = deviceReport(
          r.delivery.find((a) => String(a.id) === client.value),
          r.ready,
        ));
      client.onchange();
      if (r.enabled)
        poll = setTimeout(
          () => {
            if (root.isConnected && dlg.open) load();
          },
          r.running || !r.last ? 2500 : 60000,
        );
    } catch (e) {
      if (ticket === serial && root.isConnected) {
        error(e);
        run.disabled = false;
      }
    }
  }
  duration.onchange = () => load();
  run.onclick = () => load(true);
  load();
};

function openJournal() {
  modal(
    "Журнал FreeNet",
    `<div id="traffic">
 <div class="actions logtabs"><button type="button" data-tab="vpn">${icon("pc")}Соединения</button><button type="button" data-tab="sub">${icon("mail")}Подписки</button><button type="button" data-tab="audit">${icon("book")}Действия</button></div>
 <div class="actions logtools"><input type="search" id="term" aria-label="Поиск по журналу" placeholder="Имя, устройство, IP, адрес или порт">
 <select id="kind" aria-label="Вход"><option value="">Все входы</option><option value="tls">TLS</option><option value="reality">REALITY</option></select>
 <select id="net" aria-label="Фильтр событий"><option value="">Все события</option><option>TCP</option><option>UDP</option><option>Блокировка</option><option>Без метки</option></select>
 <button type="button" id="freeze">Пауза</button></div>
 <div id="lognote" role="status"></div><div class="paper" id="logtable"></div>
 <div class="actions"><button type="button" id="prevlog">Назад</button><span id="logcount"></span><button type="button" id="nextlog">Далее</button><button type="button" id="copylog">Копировать запись</button></div>
 <fieldset id="logdetail"></fieldset><small>Время Алматы. До 800 строк Xray за сутки. Метка указывает на ключ приложения, его копии неразличимы. Точный профиль и путь внутри HTTPS в журнале Xray не видны.</small></div>`,
  );
  const root = $("#traffic"),
    table = $("#logtable"),
    detail = $("#logdetail"),
    search = $("#term"),
    kind = $("#kind"),
    net = $("#net"),
    freeze = $("#freeze");
  let tab = "vpn",
    page = 0,
    events = [],
    audit = [],
    paused = false,
    choice = 0,
    summary = "",
    warning = "",
    tick,
    serial = 0;
  const stamp = (t) =>
    new Date(t).toLocaleString("ru-RU", {
      timeZone: "Asia/Almaty",
      dateStyle: "short",
      timeStyle: "medium",
    });
  function paint() {
    const text = search.value.toLowerCase().trim(),
      isVpn = tab === "vpn";
    for (const b of root.querySelectorAll("[data-tab]"))
      b.classList.toggle("selected", b.dataset.tab === tab);
    kind.hidden = net.hidden = !isVpn;
    const list = (tab === "audit" ? audit : events).filter((a) => {
      if (
        isVpn &&
        (a.kind === "sub" ||
          (kind.value && a.kind !== kind.value) ||
          (net.value && ![a.proto, a.status, a.device].includes(net.value)))
      )
        return false;
      if (tab === "sub" && a.kind !== "sub") return false;
      return (
        !text ||
        Object.values(a).join(" ").toLowerCase().includes(text) ||
        stamp(a.time).includes(text)
      );
    });
    const size = 75;
    page = Math.max(0, Math.min(page, Math.ceil(list.length / size) - 1));
    const shown = list.slice(page * size, page * size + size);
    const head =
      tab === "audit"
        ? ["Дата и время", "Действие"]
        : [
            "Дата и время",
            "Подписка",
            "Устройство",
            "IP клиента",
            "Вход",
            "Протокол",
            "Назначение",
            "Результат",
          ];
    const fields = (a) =>
      tab === "audit"
        ? [stamp(a.time), a.msg]
        : [
            stamp(a.time),
            a.owner,
            a.device + (a.app ? " №" + a.app : ""),
            a.ip || "Нет данных",
            a.entry,
            a.proto,
            a.target,
            a.status,
          ];
    $("#lognote").textContent =
      (paused ? "Пауза" : "Обновление каждые 5 секунд") +
      (warning && isVpn ? " / " + warning : "");
    $("#logcount").textContent = shown.length
      ? page * size +
        1 +
        "…" +
        (page * size + shown.length) +
        " из " +
        list.length
      : "Записей нет";
    $("#prevlog").disabled = page === 0;
    $("#nextlog").disabled = (page + 1) * size >= list.length;
    $("#copylog").disabled = !shown.length;
    table.innerHTML = `<table><thead><tr>${head.map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>${shown
      .map(
        (a, i) =>
          `<tr tabindex="0" data-line="${i}" class="${a.route === "blocked" ? "denied" : ""}">${fields(
            a,
          )
            .map((v) => `<td title="${esc(v)}">${esc(v)}</td>`)
            .join("")}</tr>`,
      )
      .join("")}</tbody></table>`;
    function select(index) {
      choice = index;
      const a = shown[index];
      table
        .querySelectorAll("[data-line]")
        .forEach((tr, i) => tr.classList.toggle("picked", i === index));
      if (!a) {
        summary = "";
        detail.textContent = "По текущим фильтрам записей нет.";
        return;
      }
      const pairs = head.map((h, i) => [h, fields(a)[i]]);
      if (tab !== "audit")
        pairs.push(
          ["Модель", a.model || "Нет данных"],
          ["Порт клиента", a.srcPort || "Нет данных"],
          ["Маршрут", a.route],
          [isVpn ? "Возможные профили" : "Формат", a.profile],
        );
      summary = pairs.map(([h, v]) => h + "  " + v).join("\n");
      detail.innerHTML =
        "<legend>Сведения</legend>" +
        pairs
          .map(([h, v]) => `<div><small>${esc(h)}</small>${esc(v)}</div>`)
          .join("");
    }
    select(shown[choice] ? choice : 0);
    table.onclick = (e) => {
      const tr = e.target.closest("[data-line]");
      if (tr) {
        paused = true;
        freeze.textContent = "Продолжить";
        select(+tr.dataset.line);
        $("#lognote").textContent = "Пауза";
      }
    };
    table.onkeydown = (e) => {
      if (e.key === "Enter") e.target.click();
    };
  }
  async function refreshLogs() {
    clearTimeout(tick);
    const id = ++serial;
    if (!root.isConnected || !dlg.open) return;
    if (!paused && !document.hidden) {
      try {
        if (tab === "audit") {
          const r = await api();
          if (id !== serial || !root.isConnected) return;
          audit = r.events.map((x) => ({
            time: x.t * 1000,
            msg: x.msg.replace(/^\w+/, (w) => ops[w] || w),
          }));
        } else {
          const r = await api({ op: "connections" });
          if (id !== serial || !root.isConnected) return;
          events = r.events;
          warning = r.warning;
        }
        if (!paused) paint();
      } catch (err) {
        if (root.isConnected) $("#lognote").textContent = err.message;
      }
    }
    if (id === serial && root.isConnected) tick = setTimeout(refreshLogs, 5000);
  }
  function reset() {
    page = choice = table.scrollTop = 0;
    paint();
  }
  root.querySelectorAll("[data-tab]").forEach(
    (b) =>
      (b.onclick = () => {
        tab = b.dataset.tab;
        paused = false;
        freeze.textContent = "Пауза";
        reset();
        refreshLogs();
      }),
  );
  search.oninput = kind.onchange = net.onchange = reset;
  freeze.onclick = () => {
    paused = !paused;
    freeze.textContent = paused ? "Продолжить" : "Пауза";
    paint();
    refreshLogs();
  };
  for (const [id, dir] of [
    ["#prevlog", -1],
    ["#nextlog", 1],
  ])
    $(id).onclick = () => {
      paused = true;
      freeze.textContent = "Продолжить";
      page += dir;
      choice = table.scrollTop = 0;
      paint();
    };
  $("#copylog").onclick = async () => {
    try {
      await navigator.clipboard.writeText(summary);
      $("#lognote").textContent = "Запись скопирована";
    } catch {
      $("#lognote").textContent = "Выделите сведения и нажмите Ctrl+C";
    }
  };
  search.focus();
  paint();
  refreshLogs();
}
