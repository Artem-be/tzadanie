"use strict";

let historyPanel = document.querySelector("#history");
let busy = false;
let expired = false;

async function refresh() {
  if (busy || expired || document.hidden) return;
  busy = true;
  try {
    const url = new URL(historyPanel.dataset.api, location.origin);
    url.searchParams.set("page", historyPanel.dataset.page);
    const response = await fetch(url, {cache: "no-store"});
    if (response.status === 401) {
      expired = true;
      document.querySelector("#sync").textContent = "Сессия завершилась. Войдите снова, чтобы получить новые статусы.";
      return;
    }
    if (!response.ok) throw new Error();
    const data = await response.json();
    const rows = Array.from(historyPanel.querySelectorAll("tr[data-id]"));
    const samePage = rows.length === data.results.length
      && rows.every((row, index) => row.dataset.id === String(data.results[index].id))
      && historyPanel.dataset.count === String(data.count);
    if (!samePage) {
      const page = await fetch(location.href, {cache: "no-store"});
      if (!page.ok) throw new Error();
      const fresh = new DOMParser().parseFromString(await page.text(), "text/html").querySelector("#history");
      if (!fresh) throw new Error();
      historyPanel.replaceWith(fresh);
      historyPanel = fresh;
      return;
    }
    let changed = 0;
    rows.forEach((row, index) => {
      const item = data.results[index];
      const pill = row.querySelector(".pill");
      const reason = row.querySelector(".reason");
      if (pill.textContent !== item.status_label || reason.textContent !== (item.rejection_reason || "—")) {
        pill.className = "pill " + item.status;
        pill.textContent = item.status_label;
        reason.textContent = item.rejection_reason || "—";
        changed++;
      }
    });
    document.querySelector("#sync").textContent = changed ? "Результаты проверки обновлены." : "";
  } catch {
    document.querySelector("#sync").textContent = "Обновление временно недоступно. Повторим автоматически.";
  } finally {
    busy = false;
  }
}

window.setInterval(refresh, 15000);
document.addEventListener("visibilitychange", refresh);

