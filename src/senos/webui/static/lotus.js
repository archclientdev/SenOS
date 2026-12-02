"use strict";

// Draws the SenOS lotus. bloom(0) is a bud, bloom(1) is fully open.
const Lotus = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const PETAL = "M0 0C-30-22-31-76 0-112C31-76 30-22 0 0Z";
  // [open angle, scale, fill], painted back to front.
  const PETALS = [
    [-80, 0.86, "#b93b70"],
    [80, 0.86, "#b93b70"],
    [-52, 0.96, "#d94f87"],
    [52, 0.96, "#d94f87"],
    [-27, 1.02, "#f170a0"],
    [27, 1.02, "#f170a0"],
    [0, 1.1, "#fda5c3"],
    [-61, 0.64, "#f891b4"],
    [61, 0.64, "#f891b4"],
  ];

  function shape(name, attributes) {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  }

  function draw(svg) {
    svg.append(
      shape("ellipse", { cx: 62, cy: 172, rx: 54, ry: 13, fill: "#2f7d5c" }),
      shape("ellipse", { cx: 184, cy: 178, rx: 46, ry: 11, fill: "#276b4f" }),
    );
    const petals = PETALS.map(([angle, scale, fill]) => {
      const node = shape("path", { d: PETAL, fill, class: "petal" });
      svg.append(node);
      return { node, angle, scale };
    });
    const pod = shape("g", { class: "pod" });
    pod.append(shape("ellipse", { cx: 120, cy: 150, rx: 25, ry: 12, fill: "#f5d06f" }));
    for (const [x, y] of [[108, 148], [120, 145], [132, 148], [114, 154], [127, 154]]) {
      pod.append(shape("circle", { cx: x, cy: y, r: 2.6, fill: "#a97d1f" }));
    }
    svg.append(pod);

    function bloom(fraction) {
      const open = Math.min(Math.max(fraction, 0), 1);
      for (const { node, angle, scale } of petals) {
        const current = angle * (0.16 + 0.84 * open);
        node.style.transform = `translate(120px, 160px) rotate(${current}deg) scale(${scale})`;
      }
      pod.style.opacity = String(Math.max(open - 0.55, 0) / 0.45);
    }

    bloom(0);
    return { bloom };
  }

  return { draw };
})();
