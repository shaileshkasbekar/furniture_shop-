/* Admin dashboard: charts (Chart.js) and sidebar toggle. */
(function () {
  "use strict";
  const toggle = document.querySelector("[data-sidebar-toggle]");
  const sidebar = document.querySelector(".admin-sidebar");
  if (toggle && sidebar) toggle.addEventListener("click", function () { sidebar.classList.toggle("open"); });

  if (!window.Chart) return;
  const brown = "#3e2c20", caramel = "#a9774f", sand = "#d8c6ad";
  Chart.defaults.font.family = '"DM Sans", system-ui, sans-serif';
  Chart.defaults.color = "#8a7b6d";

  function readJSON(id) {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }
  const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

  const revenue = readJSON("revenue-data");
  const revenueCanvas = document.getElementById("revenueChart");
  if (revenue && revenueCanvas) {
    new Chart(revenueCanvas, {
      data: {
        labels: revenue.labels,
        datasets: [
          { type: "line", label: "Revenue", data: revenue.revenue, borderColor: brown, backgroundColor: "rgba(169,119,79,.12)",
            fill: true, tension: .35, pointRadius: 0, pointHoverRadius: 4, yAxisID: "y" },
          { type: "bar", label: "Orders", data: revenue.orders, backgroundColor: sand, borderRadius: 4, yAxisID: "y1" }
        ]
      },
      options: {
        maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8 } },
          tooltip: { callbacks: { label: function (ctx) {
            return ctx.dataset.label + ": " + (ctx.dataset.yAxisID === "y" ? inr.format(ctx.parsed.y) : ctx.parsed.y);
          } } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 8 } },
          y: { beginAtZero: true, grid: { color: "#efe7dc" }, ticks: { callback: function (v) { return inr.format(v); } } },
          y1: { beginAtZero: true, position: "right", grid: { display: false }, ticks: { precision: 0 } }
        }
      }
    });
  }

  const status = readJSON("status-data");
  const statusCanvas = document.getElementById("statusChart");
  if (status && statusCanvas) {
    new Chart(statusCanvas, {
      type: "doughnut",
      data: { labels: status.labels, datasets: [{ data: status.values, borderWidth: 0,
        backgroundColor: ["#e2c9a6", "#c9a27c", caramel, "#8a6447", "#6b4f3a", brown, "#c98f84"] }] },
      options: { maintainAspectRatio: false, cutout: "68%",
        plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8, font: { size: 11 } } } } }
    });
  }
})();
