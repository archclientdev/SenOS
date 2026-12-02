"use strict";

// Shared helpers for SenOS app windows. Data from the system is only ever
// inserted as text, never as HTML.
const SenOS = (() => {
  const KEY = "senos-token";
  const fromHash = new URLSearchParams(location.hash.slice(1)).get("token");
  let token = fromHash;
  if (fromHash) {
    try {
      sessionStorage.setItem(KEY, fromHash);
    } catch {
      /* storage may be unavailable; the token stays in memory */
    }
    history.replaceState(null, "", location.pathname);
  } else {
    try {
      token = sessionStorage.getItem(KEY);
    } catch {
      token = null;
    }
  }

  async function call(path, body) {
    const options = { headers: { "X-SenOS-Token": token || "" } };
    if (body !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    const response = await fetch(path, options);
    let data = {};
    try {
      data = await response.json();
    } catch {
      data = {};
    }
    return { status: response.status, ok: response.ok, data };
  }

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name === "class") node.className = value;
      else if (name === "text") node.textContent = value;
      else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else if (typeof value === "boolean") node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  function size(bytes) {
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = bytes;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
      value /= 1024;
      unit += 1;
    }
    const digits = value < 10 && unit > 0 ? 1 : 0;
    return `${value.toLocaleString("vi-VN", { maximumFractionDigits: digits })} ${units[unit]}`;
  }

  // The back end exits when no window has called it for a few minutes.
  function heartbeat(onChange) {
    setInterval(async () => {
      try {
        const reply = await call("/api/ping", {});
        onChange(reply.ok);
      } catch {
        onChange(false);
      }
    }, 10000);
  }

  return { call, el, size, heartbeat };
})();
