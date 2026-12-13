// Painted wand swatches and shutter. Turns every .swatch button into a Mickey-shaped watercolor blot with a
// pencil-sketched ring (it draws itself while the wand hovers, then is inked in navy
// once picked). The shutter becomes a round watercolor blot of the picked color with an inked camera.
// Load after the page's own script, or anywhere: it waits for the buttons to appear.
(() => {
  const base = new URL(".", document.currentScript.src).href;
  const NS = "http://www.w3.org/2000/svg";
  // bump whenever the daubs are repainted, so browsers never show a stale cached paint
  const V = "?v=wc1";

  // tiny seeded random so each swatch gets its own wobble, the same every load
  function rand(seed) {
    let s = seed >>> 0 || 1;
    return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  }
  const hash = (str) => [...str].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

  // an inked circle: round and even, with a slight overlap where the pen closes it
  function sketchLoop(r, cx, cy, rnd) {
    const start = rnd() * Math.PI * 2;
    const turns = 1.05 + rnd() * 0.03;
    const n = 40;
    const pts = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      const a = start + t * turns * Math.PI * 2;
      const rr = r * (1 + Math.sin(a * 2 + rnd()) * 0.008 + (t - 0.5) * 0.02);
      pts.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr * 0.98]);
    }
    let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 1; i < pts.length - 1; i++) {
      const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
      d += ` Q${pts[i][0].toFixed(1)} ${pts[i][1].toFixed(1)} ${mx.toFixed(1)} ${my.toFixed(1)}`;
    }
    return d;
  }

  // four-point twinkle drawn as one inked outline with slightly uneven arms
  function sketchStar(x, y, s, rnd) {
    const arm = (k) => s * (0.85 + rnd() * 0.3) * k;
    const w = s * 0.22;
    return `M${x} ${y - arm(1)} Q${x + w * 0.4} ${y - w * 0.4} ${x + arm(1)} ${y} ` +
      `Q${x + w * 0.4} ${y + w * 0.4} ${x} ${y + arm(1)} Q${x - w * 0.4} ${y + w * 0.4} ${x - arm(1)} ${y} ` +
      `Q${x - w * 0.4} ${y - w * 0.4} ${x} ${y - arm(1)}Z`;
  }

  // halo around each swatch, the same glow the wand line has
  const GLOW = {
    blue: "rgba(42,142,219,0.75)", green: "rgba(95,212,108,0.75)", pink: "rgba(230,85,210,0.75)",
    purple: "rgba(178,62,214,0.75)", red: "rgba(220,58,78,0.75)", gold: "rgba(255,200,70,0.75)",
    silver: "rgba(220,228,240,0.7)",
  };

  function el(tag, attrs) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function paint(btn) {
    const name = (btn.dataset.name || "").toLowerCase();
    if (!name || btn.dataset.painted) return;
    btn.dataset.painted = "1";
    const rnd = rand(hash(name));
    btn.classList.add("painted");
    btn.style.setProperty("--daub", `url("${base}daubs/wc-mickey-${name}.png${V}")`);   // a watercolor blot in the Disney ears shape
    btn.style.setProperty("--glow", GLOW[name] || "rgba(255,255,255,0.6)");
    btn.style.setProperty("--tilt", `${((rnd() - 0.5) * 6).toFixed(1)}deg`);

    const svg = el("svg", { class: "pp-magic", viewBox: "0 0 100 100", "aria-hidden": "true" });
    const loop = sketchLoop(43, 50, 51, rnd);
    svg.append(el("path", { class: "pp-hover", d: loop, pathLength: 1 }));
    btn.append(svg);
    // the shutter wears whichever color is picked, and the highlight slides to it
    const picked = () => {
      if (btn.getAttribute("aria-pressed") !== "true") return;
      paintShutter(name);
      placeHighlight();
    };
    new MutationObserver(picked).observe(btn, { attributes: true, attributeFilter: ["aria-pressed"] });
    picked();
  }

  // The picked color sits on a soft highlight that slides up and down the rail as the color
  // changes, so a swipe through the colors reads at a glance.
  function placeHighlight() {
    const on = document.querySelector('.swatch.painted[aria-pressed="true"]');
    const wrap = on && on.parentElement;
    if (!wrap) return;
    let hl = wrap.querySelector(":scope > .pp-highlight");
    if (!hl) {
      hl = document.createElement("span");
      hl.className = "pp-highlight";
      hl.setAttribute("aria-hidden", "true");
      wrap.prepend(hl);
      void hl.offsetWidth;   // place it before turning on the slide, so it doesn't fly in from the top
      wrap.classList.add("pp-has-highlight");
    }
    hl.style.setProperty("--y", `${on.offsetTop + on.offsetHeight / 2}px`);
  }
  window.addEventListener("resize", placeHighlight);

  // shutter: a round watercolor blot of the current color with an inked camera on it
  function paintShutter(name) {
    const sh = document.querySelector(".shutter");
    if (!sh) return;
    if (!sh.dataset.painted) {
      sh.dataset.painted = "1";
      sh.classList.add("painted");
      const svg = el("svg", { class: "pp-shutter-ring", viewBox: "0 0 100 100", "aria-hidden": "true" });
      // a little camera inked onto the paint, so it's clear this button takes the photo
      const cam = el("g", { class: "pp-camera" });
      const camPaths = [
        // body, with the bump on top for the viewfinder, drawn a touch wobbly
        "M31.5 42.2 Q31 38.6 34.6 38.4 L41.2 38.1 L43.6 34.3 Q44.4 33.2 46 33.3 L54.3 33.1 Q55.8 33.2 56.5 34.4 L58.9 38.2 L65.6 38.5 Q69.2 38.7 68.8 42.4 L68.5 62.6 Q68.4 66.1 64.9 66.2 L35.3 66.6 Q31.8 66.5 31.7 63 Z",
        // lens ring and inner lens
        "M50.2 43.1 C57.4 43 61.6 47.6 61.4 52.6 C61.2 58.1 56.7 61.8 50 61.7 C43.6 61.6 38.9 57.6 39.1 52.3 C39.3 47.1 43.6 43.2 50.2 43.1 Z",
        "M50 47.6 C53.4 47.5 56 49.6 55.9 52.5 C55.8 55.3 53.3 57.4 50.1 57.3 C46.8 57.2 44.4 55.2 44.5 52.4 C44.6 49.6 47 47.7 50 47.6 Z",
        // shutter release on the left shoulder
        "M35.4 38.3 L35.6 35.6 Q35.7 34.8 36.6 34.8 L39.4 34.9 Q40.2 35 40.1 35.8 L40 38.2",
      ];
      for (const cls of ["pp-cam-under", "pp-cam-ink"]) {
        const g = el("g", { class: cls });
        camPaths.forEach((d) => g.append(el("path", { d })));
        g.append(el("circle", { cx: 63.2, cy: 44.1, r: 1.7 }));   // flash
        cam.append(g);
      }
      svg.append(cam);
      sh.append(svg);
    }
    sh.style.setProperty("--shutter-paint", `url("${base}daubs/wc-shutter-${name}.png${V}")`);
    sh.classList.remove("pp-swap");
    void sh.offsetWidth;
    sh.classList.add("pp-swap");
  }

  function paintAll(root = document) {
    root.querySelectorAll(".swatch").forEach(paint);
  }
  // preload the shutter paints so switching colors never flashes empty
  for (const n of ["blue", "green", "pink", "purple", "gold", "red", "silver"]) new Image().src = `${base}daubs/wc-shutter-${n}.png${V}`;

  paintAll();
  new MutationObserver(() => paintAll()).observe(document.documentElement, { childList: true, subtree: true });
  window.paintSwatch = paint;
})();
