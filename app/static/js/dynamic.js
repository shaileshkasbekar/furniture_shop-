/* Nook & Nest — dynamic UI: AJAX cart/wishlist, live search, scroll reveal, header + back-to-top.
   Everything degrades gracefully: without JS the forms and search still work normally. */
(function () {
  "use strict";

  // ---------------------------------------------------------------- toast messages
  function toast(message, type) {
    let stack = document.querySelector(".flash-stack");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "flash-stack";
      stack.setAttribute("role", "status");
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    const alert = document.createElement("div");
    alert.className = "alert alert-" + (type || "success") + " toast-in";
    alert.textContent = message;
    stack.appendChild(alert);
    setTimeout(function () { alert.classList.add("toast-out"); }, 3200);
    setTimeout(function () { alert.remove(); }, 3700);
  }

  // ---------------------------------------------------------------- header badges
  function setBadge(link, count) {
    if (!link) return;
    let badge = link.querySelector(".count");
    if (!count) { if (badge) badge.remove(); return; }
    if (!badge) { badge = document.createElement("span"); badge.className = "count"; link.appendChild(badge); }
    badge.textContent = count;
    link.classList.remove("bump");
    void link.offsetWidth; // restart animation
    link.classList.add("bump");
  }

  // ---------------------------------------------------------------- AJAX forms
  document.addEventListener("submit", function (event) {
    const form = event.target.closest("form[data-ajax]");
    if (!form || !window.fetch) return;
    const submitter = event.submitter;
    if (submitter && submitter.name === "buy_now") return; // "Buy now" goes to the bag page normally
    event.preventDefault();

    const button = submitter || form.querySelector("[type=submit]");
    if (button) button.disabled = true;
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "fetch", "Accept": "application/json" },
      credentials: "same-origin",
    })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        if (form.dataset.ajax === "cart") {
          setBadge(document.querySelector("[data-cart-link]"), data.count);
          toast(data.message, data.ok ? "success" : "warning");
          if (data.ok && button) {
            const original = button.innerHTML;
            button.classList.add("added");
            button.innerHTML = '<i class="bi bi-check2 me-1"></i> Added';
            setTimeout(function () { button.innerHTML = original; button.classList.remove("added"); }, 1600);
          }
        } else {
          setBadge(document.querySelector("[data-wish-link]"), data.count);
          const btn = form.querySelector(".wish-btn");
          if (btn) {
            btn.classList.toggle("active", data.saved);
            btn.innerHTML = '<i class="bi ' + (data.saved ? "bi-heart-fill" : "bi-heart") + '"></i>';
            btn.classList.add("pop");
            setTimeout(function () { btn.classList.remove("pop"); }, 400);
          }
          toast(data.message, data.saved ? "success" : "info");
          const col = form.closest("[data-wishlist-page] > .col");
          if (col && !data.saved) { col.classList.add("fade-away"); setTimeout(function () { col.remove(); }, 350); }
        }
      })
      .catch(function () { form.removeAttribute("data-ajax"); form.submit(); }) // fall back to a normal post
      .finally(function () { if (button) button.disabled = false; });
  });

  // ---------------------------------------------------------------- live search
  const input = document.querySelector("[data-live-search]");
  if (input && window.fetch) {
    const box = document.createElement("div");
    box.className = "search-suggest";
    box.hidden = true;
    input.parentElement.appendChild(box);
    let timer = null, lastQuery = "";

    function render(data) {
      box.innerHTML = "";
      if (!data.results.length) {
        const empty = document.createElement("div");
        empty.className = "suggest-empty";
        empty.textContent = "No pieces match “" + lastQuery + "”";
        box.appendChild(empty);
      }
      data.results.forEach(function (item) {
        const a = document.createElement("a");
        a.className = "suggest-item";
        a.href = item.url;
        const img = document.createElement("img");
        img.src = item.image; img.alt = "";
        const text = document.createElement("div");
        const name = document.createElement("strong"); name.textContent = item.name;
        const meta = document.createElement("span"); meta.textContent = item.category + " · " + item.price;
        text.append(name, meta);
        a.append(img, text);
        box.appendChild(a);
      });
      if (data.results.length) {
        const all = document.createElement("a");
        all.className = "suggest-all";
        all.href = data.all_url;
        all.textContent = "See all results →";
        box.appendChild(all);
      }
      box.hidden = false;
    }

    input.addEventListener("input", function () {
      clearTimeout(timer);
      const q = input.value.trim();
      if (q.length < 2) { box.hidden = true; return; }
      timer = setTimeout(function () {
        lastQuery = q;
        fetch(input.dataset.liveSearch + "?q=" + encodeURIComponent(q), { headers: { "Accept": "application/json" } })
          .then(function (r) { return r.json(); })
          .then(function (data) { if (q === input.value.trim()) render(data); })
          .catch(function () { box.hidden = true; });
      }, 220);
    });
    input.addEventListener("keydown", function (e) { if (e.key === "Escape") box.hidden = true; });
    document.addEventListener("click", function (e) { if (!input.parentElement.contains(e.target)) box.hidden = true; });
    input.addEventListener("focus", function () { if (box.childElementCount && input.value.trim().length >= 2) box.hidden = false; });
  }

  // ---------------------------------------------------------------- scroll reveal
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if ("IntersectionObserver" in window && !reduceMotion) {
    const targets = document.querySelectorAll(
      "main .product-card, main .category-tile, main .value-card, main .section-title, main .usp, main .editorial-img, main .newsletter, main .stat-tile");
    const observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          const el = entry.target;
          el.classList.add("in");
          observer.unobserve(el);
          setTimeout(function () { el.style.transitionDelay = ""; }, 1000); // keep hover effects snappy
        }
      });
    }, { rootMargin: "0px 0px -40px 0px", threshold: 0.08 });
    targets.forEach(function (el, i) {
      el.classList.add("reveal");
      el.style.transitionDelay = (i % 4) * 70 + "ms";
      observer.observe(el);
    });
  }

  // ---------------------------------------------------------------- header + back to top
  const header = document.querySelector(".site-header");
  const topBtn = document.createElement("button");
  topBtn.className = "back-to-top";
  topBtn.type = "button";
  topBtn.setAttribute("aria-label", "Back to top");
  topBtn.innerHTML = '<i class="bi bi-arrow-up"></i>';
  topBtn.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" }); });
  if (header) document.body.appendChild(topBtn);

  let ticking = false;
  window.addEventListener("scroll", function () {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      const y = window.scrollY;
      if (header) header.classList.toggle("scrolled", y > 12);
      topBtn.classList.toggle("show", y > 700);
      ticking = false;
    });
  }, { passive: true });
})();
