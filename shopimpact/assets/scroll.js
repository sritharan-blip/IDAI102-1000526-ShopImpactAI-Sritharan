// The request appears after the content in the same Streamlit rerun.
(() => {
  const request = document.getElementById("si-scroll-request");
  if (!request || request.dataset.handled) return;
  request.dataset.handled = "true";
  const { page, section, reduce } = request.dataset;
  const pageSelector = ".st-key-" + CSS.escape(page);
  const sectionSelector = "#si-jump-" + CSS.escape(section) +
    ", .st-key-si_jump_" + CSS.escape(section.replaceAll("-", "_"));
  const expires = performance.now() + 1600;

  function jump() {
    if (!request.isConnected) return;
    const view = document.querySelector(pageSelector);
    const destination = section ? view?.querySelector(sectionSelector) : view;
    if (!destination?.getClientRects().length || destination.closest('[data-stale="true"]')) {
      if (performance.now() < expires) requestAnimationFrame(jump);
      return;
    }
    const heading = destination.querySelector("h1, h2, h3, h4, [role=alert], strong") || destination;
    heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: true });

    const calm = reduce === "1" || matchMedia("(prefers-reduced-motion: reduce)").matches;
    const target = section ? destination : document.querySelector(".si-topline");
    if (!target) return;
    target.style.scrollMarginTop = "4.5rem";
    target.scrollIntoView({ block: "start", behavior: calm ? "instant" : "smooth" });
  }

  requestAnimationFrame(() => requestAnimationFrame(jump));
})();
