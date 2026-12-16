/* Nook & Nest storefront behaviour (no inline scripts: compatible with the strict CSP). */
(function () {
  "use strict";
  const placeholder = document.documentElement.dataset.placeholder;

  // Broken image fallback
  document.addEventListener("error", function (event) {
    const el = event.target;
    if (el.tagName === "IMG" && placeholder && !el.dataset.fallback) {
      el.dataset.fallback = "1";
      el.src = placeholder;
    }
  }, true);

  // Auto-dismiss flash messages
  document.querySelectorAll(".flash-stack .alert").forEach(function (alert, i) {
    setTimeout(function () {
      if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(alert).close();
    }, 5000 + i * 600);
  });

  // Quantity steppers
  document.querySelectorAll("[data-qty]").forEach(function (wrap) {
    const input = wrap.querySelector("input");
    wrap.querySelectorAll("button[data-step]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const min = parseInt(input.min || "0", 10);
        const max = parseInt(input.max || "99", 10);
        const next = (parseInt(input.value || "0", 10) || 0) + parseInt(btn.dataset.step, 10);
        input.value = Math.max(min, Math.min(max, next));
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });
    });
  });

  // Product gallery
  const main = document.querySelector("[data-gallery-main]");
  document.querySelectorAll("[data-gallery-thumb]").forEach(function (thumb) {
    thumb.addEventListener("click", function () {
      if (!main) return;
      main.src = thumb.dataset.galleryThumb;
      document.querySelectorAll("[data-gallery-thumb]").forEach(function (t) { t.classList.remove("active"); });
      thumb.classList.add("active");
    });
  });

  // Confirmation for destructive actions
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  // Checkout: show new-address fields only when "Use a new address" is chosen
  const newAddress = document.querySelector("[data-new-address]");
  const radios = document.querySelectorAll("input[name='address_id']");
  function syncAddress() {
    if (!newAddress) return;
    const checked = document.querySelector("input[name='address_id']:checked");
    newAddress.hidden = !(checked && checked.value === "0");
  }
  radios.forEach(function (r) { r.addEventListener("change", syncAddress); });
  syncAddress();

  // Auto-submit selects (sort dropdown)
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // Prevent double submission of important forms
  document.querySelectorAll("form[data-once]").forEach(function (form) {
    form.addEventListener("submit", function () {
      const btn = form.querySelector("[type=submit]");
      if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Please wait…'; }
    });
  });

  // Bootstrap client-side validation styling
  document.querySelectorAll("form.needs-validation").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!form.checkValidity()) { event.preventDefault(); event.stopPropagation(); }
      form.classList.add("was-validated");
    });
  });
})();

// Order tracker progress (set via JS: inline style attributes are blocked by the CSP)
document.querySelectorAll(".tracker .bar[data-progress]").forEach(function (bar) {
  bar.style.width = bar.dataset.progress + "%";
});
