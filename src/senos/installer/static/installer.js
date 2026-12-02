"use strict";

(() => {
  const { call, el, size, heartbeat } = SenOS;
  const $ = (id) => document.getElementById(id);
  const PAGES = ["welcome", "disk", "account", "confirm", "progress"];
  const MARK = { ok: "✓", warn: "!", fail: "✕" };
  // How far the lotus has opened when each page is shown.
  const BLOOM = { welcome: 0.04, disk: 0.14, account: 0.24, confirm: 0.34 };

  const lotus = Lotus.draw($("lotus"));
  const model = {
    page: "welcome",
    state: null,
    disk: "",
    filesystem: "ext4",
    preview: null,
    next: 0,
    polling: false,
    busy: false,
    phase: "idle",
  };

  function showError(name, message) {
    const target = document.querySelector(`[data-error="${name}"]`);
    if (!target) return false;
    target.textContent = message;
    const field = document.querySelector(`#account [name="${name}"]`);
    if (field) field.setAttribute("aria-invalid", message ? "true" : "false");
    return true;
  }

  function clearErrors() {
    for (const node of document.querySelectorAll("[data-error]")) showError(node.dataset.error, "");
    $("hint").textContent = "";
  }

  function show(page) {
    model.page = page;
    for (const name of PAGES) $(`page-${name}`).hidden = name !== page;
    const current = PAGES.indexOf(page);
    document.querySelectorAll(".steps li").forEach((item, index) => {
      const done = index < current || (page === "progress" && model.phase === "done");
      item.classList.toggle("done", done);
      if (index === current && !done) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    if (page in BLOOM) lotus.bloom(BLOOM[page]);
    $("content").scrollTop = 0;
    document.querySelector(`#page-${page} h1`).focus({ preventScroll: true });
    refreshButtons();
  }

  function refreshButtons() {
    const next = $("next");
    const back = $("back");
    const { page, phase } = model;
    back.hidden = page === "welcome" || (page === "progress" && phase !== "failed");
    back.textContent = page === "progress" ? "Quay lại chỉnh sửa" : "Quay lại";
    next.hidden = page === "progress" && phase !== "done";
    next.className = page === "confirm" ? "danger" : "primary";
    next.textContent =
      page === "confirm" ? "Xóa ổ đĩa và cài SenOS" : page === "progress" ? "Khởi động lại" : "Tiếp tục";
    let allowed = !model.busy && model.state !== null;
    if (allowed && page === "welcome") {
      allowed = !model.state.checks.some((check) => check.status === "fail");
      $("hint").textContent = allowed ? "" : "Sửa các mục báo lỗi để tiếp tục";
    }
    if (allowed && page === "disk") allowed = model.disk !== "";
    if (allowed && page === "confirm") allowed = $("phrase").value === model.preview.phrase;
    next.disabled = !allowed;
    back.disabled = model.busy;
  }

  function renderChecks(checks) {
    $("checks").replaceChildren(
      ...checks.map((check) =>
        el(
          "li",
          { class: check.status },
          el("span", { class: "mark", text: MARK[check.status], "aria-hidden": "true" }),
          el("strong", { text: check.title }),
          el("small", {
            text: check.status === "ok" ? "Đạt" : check.detail,
          }),
        ),
      ),
    );
  }

  function layout(partitions, total) {
    const bar = el("div", { class: "bar", "aria-hidden": "true" });
    const legend = el("ul", { class: "legend" });
    for (const part of partitions) {
      const segment = el("span", { "data-fs": part.fstype || "none" });
      segment.style.flexGrow = String(Math.max(part.size / total, 0.02));
      bar.append(segment);
      const name = part.label || part.path;
      legend.append(el("li", { text: `${name}: ${part.fstype || "trống"}, ${size(part.size)}` }));
    }
    if (!partitions.length) legend.append(el("li", { text: "Chưa có phân vùng" }));
    return el("div", { class: "layout" }, bar, legend);
  }

  function renderDisks(disks) {
    if (!disks.some((disk) => disk.eligible && disk.path === model.disk)) model.disk = "";
    const cards = disks.map((disk) => {
      const radio = el("input", {
        type: "radio",
        name: "disk",
        value: disk.path,
        disabled: !disk.eligible,
        checked: disk.path === model.disk,
        onchange: () => {
          model.disk = disk.path;
          showError("disk", "");
          refreshButtons();
        },
      });
      const kind = [disk.path, disk.transport.toUpperCase(), disk.removable ? "tháo rời được" : ""]
        .filter(Boolean)
        .join(", ");
      const card = el(
        "label",
        { class: disk.eligible ? "disk" : "disk blocked" },
        radio,
        el(
          "span",
          {},
          el("strong", { text: disk.model || "Ổ đĩa không rõ tên" }),
          el("small", { text: kind }),
        ),
        el("span", { class: "capacity", text: size(disk.size) }),
        layout(disk.partitions, disk.size),
      );
      if (!disk.eligible) {
        card.append(
          el("ul", { class: "reasons" }, ...disk.blockers.map((text) => el("li", { text }))),
        );
      }
      return card;
    });
    $("disks").replaceChildren(...cards);
    if (!cards.length) $("disks").append(el("p", { text: "Không tìm thấy ổ đĩa nào." }));
  }

  function fillSelect(name, entries, selected) {
    const select = document.querySelector(`#account [name="${name}"]`);
    select.replaceChildren(
      ...entries.map(([value, text]) => el("option", { value, text, selected: value === selected })),
    );
  }

  function renderOptions(options) {
    $("filesystems").replaceChildren(
      ...Object.entries(options.filesystems).map(([value, text]) =>
        el(
          "label",
          {},
          el("input", {
            type: "radio",
            name: "filesystem",
            value,
            checked: value === model.filesystem,
            onchange: () => {
              model.filesystem = value;
            },
          }),
          el("span", { text }),
        ),
      ),
    );
    fillSelect("timezone", options.timezones.map((zone) => [zone, zone]), "Asia/Ho_Chi_Minh");
    fillSelect("locale", Object.entries(options.locales), "vi_VN.UTF-8");
    fillSelect("keyboard", Object.entries(options.keyboards), "us");
    if (options.nvidiaDetected) {
      $("nvidia-hint").textContent =
        "Máy có card NVIDIA. Chọn nếu là GTX 16xx hoặc RTX; Android có thể không chạy được với driver này.";
    }
  }

  async function load(initial) {
    const reply = await call("/api/state");
    if (!reply.ok) throw new Error(reply.data.error || "Không đọc được thông tin máy");
    model.state = reply.data;
    model.phase = reply.data.phase;
    $("demo-note").hidden = !reply.data.demo;
    renderChecks(reply.data.checks);
    renderDisks(reply.data.disks);
    if (initial) renderOptions(reply.data.options);
  }

  function config() {
    const form = new FormData($("account"));
    const text = (name) => String(form.get(name) || "");
    return {
      disk: model.disk,
      filesystem: model.filesystem,
      full_name: text("full_name").trim(),
      username: text("username").trim(),
      password: text("password"),
      hostname: text("hostname").trim(),
      timezone: text("timezone"),
      locale: text("locale"),
      keyboard: text("keyboard"),
      android: form.has("android"),
      nvidia: form.has("nvidia"),
    };
  }

  function showErrors(errors) {
    const general = [];
    for (const [name, message] of Object.entries(errors)) {
      if (!showError(name, message)) general.push(message);
    }
    $("hint").textContent = general.join(" ") || "Hãy sửa các mục được đánh dấu";
  }

  async function review() {
    const form = $("account");
    if (form.password.value !== form.password_again.value) {
      showError("password_again", "Hai mật khẩu không giống nhau");
      form.password_again.focus();
      return;
    }
    const reply = await call("/api/preview", config());
    if (!reply.ok) {
      const errors = reply.data.errors || { general: reply.data.error };
      if (errors.disk) show("disk");
      showErrors(errors);
      return;
    }
    model.preview = reply.data;
    renderPreview(reply.data, config());
    show("confirm");
  }

  function renderPreview(preview, chosen) {
    const { disk } = preview;
    $("confirm-lead").textContent =
      `${disk.model || disk.path} (${disk.path}, ${size(disk.size)}) sẽ được xóa trắng.`;
    $("before").replaceChildren(layout(disk.partitions, disk.size));
    $("after").replaceChildren(layout(preview.layout, disk.size));
    const rows = [
      ["Tài khoản", chosen.username],
      ["Tên máy", chosen.hostname],
      ["Múi giờ", chosen.timezone],
      ["Ngôn ngữ", model.state.options.locales[chosen.locale]],
      ["Android", chosen.android ? "Có" : "Không"],
      ["Driver NVIDIA", chosen.nvidia ? "Có" : "Không"],
    ];
    $("summary").replaceChildren(
      ...rows.flatMap(([term, value]) => [el("dt", { text: term }), el("dd", { text: value })]),
    );
    $("warnings").replaceChildren(
      ...preview.warnings.map((text) => el("p", { class: "notice", text })),
    );
    $("commands").textContent = preview.commands.join("\n");
    $("expected").textContent = preview.phrase;
    $("phrase").value = "";
    updatePhrase();
  }

  function updatePhrase() {
    if (!model.preview) return;
    const typed = $("phrase").value;
    const wanted = model.preview.phrase;
    const meter = $("phrase-meter");
    const onTrack = wanted.startsWith(typed);
    meter.style.width = `${onTrack ? (typed.length / wanted.length) * 100 : 100}%`;
    meter.className = typed === wanted ? "match" : onTrack ? "" : "wrong";
    refreshButtons();
  }

  async function install() {
    const reply = await call("/api/install", { config: config(), confirm: $("phrase").value });
    if (!reply.ok) {
      showErrors(reply.data.errors || { general: reply.data.error });
      return;
    }
    // The passwords are no longer needed in the page.
    model.next = 0;
    model.phase = "running";
    $("log").textContent = "";
    show("progress");
    poll();
  }

  function renderProgress(data) {
    model.phase = data.phase;
    $("percent").textContent = `${data.percent}%`;
    $("bar-fill").style.width = `${data.percent}%`;
    $("bar").setAttribute("aria-valuenow", String(data.percent));
    lotus.bloom(0.34 + 0.66 * (data.percent / 100));
    $("tasks").replaceChildren(
      ...data.steps.map((step) => el("li", { "data-status": step.status, text: step.title })),
    );
    if (data.log.length) {
      const log = $("log");
      const follow = log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
      const lines = (log.textContent + data.log.join("\n") + "\n").split("\n");
      log.textContent = lines.slice(-1500).join("\n");
      if (follow) log.scrollTop = log.scrollHeight;
    }
    const failed = data.phase === "failed";
    const done = data.phase === "done";
    $("failure").hidden = !failed;
    $("failure").textContent = failed ? `Cài đặt dừng lại: ${data.error}` : "";
    $("progress-title").textContent = done
      ? "SenOS đã sẵn sàng"
      : failed
        ? "Chưa cài được SenOS"
        : "Đang cài SenOS";
    $("progress-lead").textContent = done
      ? "Rút USB rồi bấm Khởi động lại."
      : failed
        ? "Xem nhật ký bên dưới để biết nguyên nhân. Bạn có thể sửa và thử lại."
        : "Giữ máy cắm điện và kết nối mạng. Đừng rút USB.";
    if (failed) $("log-box").open = true;
    if (done) {
      document.querySelectorAll(".steps li").forEach((item) => {
        item.classList.add("done");
        item.removeAttribute("aria-current");
      });
    }
    refreshButtons();
  }

  async function poll() {
    if (model.polling) return;
    model.polling = true;
    try {
      for (;;) {
        const reply = await call(`/api/progress?since=${model.next}`);
        if (!reply.ok) throw new Error(reply.data.error);
        model.next = reply.data.next;
        $("offline").hidden = true;
        renderProgress(reply.data);
        if (reply.data.phase !== "running") break;
        await new Promise((resolve) => setTimeout(resolve, 900));
      }
    } catch {
      $("offline").hidden = false;
      setTimeout(poll, 3000);
    } finally {
      model.polling = false;
    }
  }

  async function guard(task) {
    if (model.busy) return;
    model.busy = true;
    clearErrors();
    refreshButtons();
    try {
      await task();
    } catch (error) {
      $("hint").textContent = error.message || "Có lỗi xảy ra";
    } finally {
      model.busy = false;
      const message = $("hint").textContent;
      refreshButtons();
      if (message) $("hint").textContent = message;
    }
  }

  const forward = {
    welcome: async () => show("disk"),
    disk: async () => show("account"),
    account: review,
    confirm: install,
    progress: async () => {
      const reply = await call("/api/reboot", {});
      $("hint").textContent = reply.ok
        ? model.state.demo
          ? "Chế độ xem thử không khởi động lại máy."
          : "Đang khởi động lại..."
        : "Không khởi động lại được";
    },
  };

  $("next").addEventListener("click", () => guard(forward[model.page]));
  $("back").addEventListener("click", () => {
    clearErrors();
    if (model.page === "progress") {
      guard(async () => {
        await load(false);
        show("disk");
      });
    } else {
      show(PAGES[PAGES.indexOf(model.page) - 1]);
    }
  });
  $("recheck").addEventListener("click", () => guard(() => load(false)));
  $("rescan").addEventListener("click", () => guard(() => load(false)));
  $("phrase").addEventListener("input", updatePhrase);
  $("account").addEventListener("input", (event) => showError(event.target.name, ""));
  $("account").addEventListener("submit", (event) => event.preventDefault());
  for (const id of ["account", "phrase"]) {
    $(id).addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !$("next").disabled) {
        event.preventDefault();
        $("next").click();
      }
    });
  }

  heartbeat((online) => {
    $("offline").hidden = online;
  });

  show("welcome");
  guard(async () => {
    await load(true);
    if (model.phase !== "idle") {
      show("progress");
      poll();
    }
  });
})();
