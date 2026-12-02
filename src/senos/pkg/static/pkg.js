"use strict";

(() => {
  const { call, el, size, heartbeat } = SenOS;
  const $ = (id) => document.getElementById(id);
  const PERMISSIONS = {
    ACCESS_BACKGROUND_LOCATION: "Xem vị trí cả khi chạy nền",
    ACCESS_COARSE_LOCATION: "Xem vị trí gần đúng",
    ACCESS_FINE_LOCATION: "Xem vị trí chính xác",
    ACCESS_NETWORK_STATE: "Xem trạng thái mạng",
    BLUETOOTH_CONNECT: "Kết nối thiết bị Bluetooth",
    CAMERA: "Dùng máy ảnh",
    INTERNET: "Truy cập Internet",
    POST_NOTIFICATIONS: "Gửi thông báo",
    READ_CONTACTS: "Đọc danh bạ",
    READ_EXTERNAL_STORAGE: "Đọc tệp trong bộ nhớ",
    READ_MEDIA_IMAGES: "Đọc ảnh",
    READ_PHONE_STATE: "Đọc thông tin điện thoại",
    READ_SMS: "Đọc tin nhắn SMS",
    RECORD_AUDIO: "Ghi âm",
    REQUEST_INSTALL_PACKAGES: "Yêu cầu cài ứng dụng khác",
    SEND_SMS: "Gửi tin nhắn SMS",
    SYSTEM_ALERT_WINDOW: "Hiện cửa sổ đè lên ứng dụng khác",
    WRITE_EXTERNAL_STORAGE: "Ghi tệp vào bộ nhớ",
  };

  function fact(term, value) {
    return el("div", {}, el("dt", { text: term }), el("dd", { text: value }));
  }

  function render(info) {
    $("label").textContent = info.label;
    $("identity").textContent = info.label === info.package ? `Phiên bản ${info.version || "không rõ"}` : info.package;
    if (info.icon) {
      $("icon").replaceChildren(el("img", { src: info.icon, alt: "" }));
    } else {
      const words = info.label.split(".");
      $("icon").textContent = (words[words.length - 1][0] || "?").toUpperCase();
    }
    $("facts").replaceChildren(
      fact("Phiên bản", info.version || "không rõ"),
      fact("Dung lượng", size(info.size)),
      fact("Loại tệp", info.kind),
      fact("Chip", info.abis.join(", ") || "mọi loại"),
      fact("Số phần", String(info.parts)),
      fact("Android tối thiểu", info.minSdk ? `API ${info.minSdk}` : "không rõ"),
    );
    const notices = [...info.warnings];
    if (info.obbs.length) notices.push(`Kèm dữ liệu OBB: ${info.obbs.join(", ")}`);
    $("warnings").replaceChildren(...notices.map((text) => el("p", { class: "notice", text })));
    $("permission-title").textContent = info.permissions.length
      ? `Ứng dụng khai báo ${info.permissions.length} quyền`
      : "Ứng dụng không khai báo quyền nào";
    $("permissions").replaceChildren(
      ...info.permissions.map((name) => {
        const short = name.split(".").pop();
        return el("li", {}, el("span", { text: PERMISSIONS[short] || short }), el("small", { text: name }));
      }),
    );
    $("source").textContent = `Tệp: ${info.file}. Chỉ cài gói từ nguồn bạn tin tưởng.`;
    $("package").hidden = false;
    $("install").hidden = false;
    $("install").focus();
  }

  function renderState(state) {
    $("status").hidden = false;
    $("status").dataset.phase = state.phase;
    $("message").textContent = state.message;
    const percent = state.phase === "failed" ? 0 : state.percent;
    $("bar-fill").style.width = `${percent}%`;
    $("bar").setAttribute("aria-valuenow", String(percent));
    const running = state.phase === "running";
    const finished = state.phase === "done" || state.phase === "unconfirmed";
    $("install").hidden = running || finished;
    $("install").disabled = false;
    $("install").textContent = state.phase === "failed" ? "Thử lại" : "Cài đặt";
    $("launch").hidden = !finished;
    $("close").textContent = running ? "Ẩn cửa sổ" : "Đóng";
    $("status").scrollIntoView({ block: "nearest" });
  }

  async function poll() {
    try {
      const reply = await call("/api/progress");
      if (!reply.ok) throw new Error(reply.data.error);
      $("offline").hidden = true;
      renderState(reply.data);
      if (reply.data.phase === "running") setTimeout(poll, 700);
    } catch {
      $("offline").hidden = false;
      setTimeout(poll, 3000);
    }
  }

  async function install() {
    $("install").disabled = true;
    const reply = await call("/api/install", {});
    if (reply.ok) {
      poll();
    } else {
      renderState({ phase: "failed", message: reply.data.error || "Không bắt đầu được", percent: 0 });
    }
  }

  async function launch() {
    $("launch").disabled = true;
    $("message").textContent = "Đang mở ứng dụng...";
    const reply = await call("/api/launch", {});
    $("message").textContent = reply.ok ? "Đã mở ứng dụng." : reply.data.error;
    $("launch").disabled = false;
  }

  async function start() {
    try {
      const reply = await call("/api/package");
      if (!reply.ok || reply.data.error) throw new Error(reply.data.error || "Không đọc được gói");
      render(reply.data.package);
    } catch (error) {
      $("problem-text").textContent = error.message;
      $("problem").hidden = false;
      $("close").textContent = "Đóng";
    } finally {
      $("loading").hidden = true;
    }
  }

  $("install").addEventListener("click", install);
  $("launch").addEventListener("click", launch);
  $("close").addEventListener("click", () => window.close());
  heartbeat((online) => {
    $("offline").hidden = online;
  });
  start();
})();
