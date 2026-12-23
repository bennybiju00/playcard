// Fades sections in as they scroll into view. Kept separate from the 3D scene,
// so content never waits for three.js to download.
(function () {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.documentElement.classList.add("js");
  const items = Array.from(document.querySelectorAll(".reveal"));
  if (reduced) { items.forEach((el) => el.classList.add("visible")); return; }

  let pending = false;
  function check() {
    pending = false;
    const limit = window.innerHeight * 0.95;
    for (const el of items) {
      if (!el.classList.contains("visible") && el.getBoundingClientRect().top < limit) {
        el.classList.add("visible");
      }
    }
  }
  function schedule() { if (!pending) { pending = true; requestAnimationFrame(check); } }

  check();
  ["scroll", "resize", "load", "hashchange"].forEach((name) => window.addEventListener(name, schedule, { passive: true }));
})();

// Show that a sign-up is being sent, and stop a double click from sending it twice
for (const form of document.querySelectorAll(".signup")) {
  const button = form.querySelector("button");
  const label = button.textContent;
  form.addEventListener("submit", () => { button.disabled = true; button.textContent = button.dataset.busy; });
  // Coming back with the browser's Back button can restore the page as it was left
  window.addEventListener("pageshow", () => { button.disabled = false; button.textContent = label; });
}
