// The landing page's 3D hero: glowing "playcards" of AI topics floating in space.
// If anything here fails, the page still works: the hero falls back to its CSS gradient.
import * as THREE from "three";


const TOPICS = [
  ["Agents", "Tools + loops"], ["RAG", "Search + generate"], ["Evals", "Measure, don't guess"],
  ["Fine-tuning", "Teach a model"], ["Embeddings", "Meaning as numbers"], ["Reasoning", "Think step by step"],
  ["MCP", "Connect tools"], ["Multimodal", "Text, image, audio"], ["Inference", "Serve it fast"],
  ["Safety", "Guardrails"], ["Diffusion", "Noise to image"], ["Robotics", "AI with a body"],
];
const COLORS = [["#5b7cff", "#a35bff"], ["#3fd5ff", "#5b7cff"], ["#a35bff", "#ff5bd1"]];

const canvas = document.getElementById("scene");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

try {
  startScene();
} catch (error) {
  canvas.remove(); // No WebGL: the CSS gradient behind it is the fallback
  console.warn("3D scene disabled:", error);
}

function startScene() {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2)); // Sharp, but not too heavy on phones
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x06081a, 9, 22); // Far cards fade into the background
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(0, 0, 11);

  // The cards sit on a tilted ring that slowly turns, placed to the right of the text
  const ring = new THREE.Group();
  ring.rotation.set(0.35, 0, -0.18);
  const anchor = new THREE.Group();
  anchor.add(ring);
  scene.add(anchor);

  const cards = TOPICS.map(([title, subtitle], i) => {
    const angle = (i / TOPICS.length) * Math.PI * 2;
    const card = new THREE.Mesh(
      new THREE.PlaneGeometry(1.6, 2.24),
      new THREE.MeshBasicMaterial({
        map: cardTexture(title, subtitle, COLORS[i % COLORS.length], renderer),
        transparent: true,
        side: THREE.FrontSide,
        depthWrite: false,
      }),
    );
    card.userData = { angle, radius: 4.2, bob: Math.random() * Math.PI * 2, spin: (Math.random() - 0.5) * 0.4 };
    ring.add(card);
    return card;
  });

  scene.add(starfield(900));

  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener("pointermove", (e) => {
    pointer.tx = (e.clientX / window.innerWidth - 0.5) * 2;
    pointer.ty = (e.clientY / window.innerHeight - 0.5) * 2;
  });

  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    // Wide screens: cards on the right of the text. Narrow screens: cards behind it, further away
    const wide = w > 860;
    anchor.position.set(wide ? 4.6 : 0, wide ? -0.2 : 1.2, wide ? -1 : -4);
  }
  window.addEventListener("resize", resize);
  resize();

  // Only animate while the hero is on screen and the tab is visible: saves battery
  let onScreen = true;
  new IntersectionObserver(([entry]) => { onScreen = entry.isIntersecting; if (onScreen) loop(); })
    .observe(canvas);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });

  const clock = new THREE.Clock();
  let running = false;

  function frame() {
    const t = clock.getElapsedTime();
    const scroll = Math.min(window.scrollY / window.innerHeight, 1);

    pointer.x += (pointer.tx - pointer.x) * 0.05; // Ease towards the mouse for smooth motion
    pointer.y += (pointer.ty - pointer.y) * 0.05;
    anchor.rotation.y = pointer.x * 0.25;
    anchor.rotation.x = pointer.y * 0.15;

    ring.rotation.y = t * 0.12 + scroll * 1.2; // Scrolling spins the ring further
    for (const card of cards) {
      const { angle, radius, bob, spin } = card.userData;
      const r = radius + scroll * 1.5; // Cards fan out as you scroll
      card.position.set(Math.cos(angle) * r, Math.sin(t * 0.8 + bob) * 0.25, Math.sin(angle) * r);
      // Always turn the card's face towards the viewer, so no text is ever seen mirrored
      card.lookAt(camera.position);
      card.rotateZ(Math.sin(t * 0.6 + bob) * 0.08 + spin * 0.2);
    }
    renderer.render(scene, camera);
  }

  function loop() {
    if (running || reducedMotion) return;
    running = true;
    const tick = () => {
      if (!onScreen || document.hidden) { running = false; return; }
      frame();
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  frame(); // Draw once, so reduced-motion users still see the cards, standing still
  loop();
}

// Draws a card face on a 2D canvas, used as the card's texture
function cardTexture(title, subtitle, [from, to], renderer) {
  const w = 320, h = 448, c = document.createElement("canvas");
  c.width = w; c.height = h;
  const g = c.getContext("2d");

  roundRect(g, 6, 6, w - 12, h - 12, 28);
  const fill = g.createLinearGradient(0, 0, w, h);
  fill.addColorStop(0, "rgba(20, 26, 70, 0.92)");
  fill.addColorStop(1, "rgba(9, 12, 38, 0.92)");
  g.fillStyle = fill;
  g.fill();

  const edge = g.createLinearGradient(0, 0, w, h);
  edge.addColorStop(0, from);
  edge.addColorStop(1, to);
  g.lineWidth = 5;
  g.strokeStyle = edge;
  g.shadowColor = from;
  g.shadowBlur = 18;
  g.stroke();
  g.shadowBlur = 0;

  g.fillStyle = edge; // Corner pip, like a playing card
  g.beginPath(); g.arc(46, 50, 12, 0, Math.PI * 2); g.fill();
  g.font = "600 18px system-ui, sans-serif";
  g.fillStyle = "rgba(238, 240, 255, 0.55)";
  g.fillText("PLAYCARDS", 68, 57);

  g.textAlign = "center";
  g.fillStyle = "#eef0ff";
  g.font = `700 ${title.length > 9 ? 38 : 46}px system-ui, sans-serif`;
  g.fillText(title, w / 2, h / 2 + 8);
  g.font = "400 22px system-ui, sans-serif";
  g.fillStyle = "rgba(238, 240, 255, 0.65)";
  g.fillText(subtitle, w / 2, h / 2 + 48);

  g.fillStyle = edge;
  g.fillRect(w / 2 - 30, h - 70, 60, 4);

  const texture = new THREE.CanvasTexture(c);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  return texture;
}

function roundRect(g, x, y, w, h, r) {
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r);
  g.arcTo(x, y, x + w, y, r);
  g.closePath();
}

function starfield(count) {
  const positions = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    positions[i * 3] = (Math.random() - 0.5) * 40;
    positions[i * 3 + 1] = (Math.random() - 0.5) * 24;
    positions[i * 3 + 2] = -Math.random() * 20 - 2;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  return new THREE.Points(geometry, new THREE.PointsMaterial({
    color: 0x9aa8ff, size: 0.045, transparent: true, opacity: 0.7, depthWrite: false,
  }));
}
