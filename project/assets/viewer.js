/*
 * プロジェクト資料用の JSON ビューア。
 * <div class="json-view" data-src="../research/index.json" data-path="records"
 *      data-columns="id:ID,title:テーマ,status:状態"></div>
 * のように置くと、JSON の配列を絞り込み付きの表として表示する。
 * fetch を使うので、リポジトリのルートで `python3 -m http.server` を起動して開く。
 */
(() => {
  "use strict";
  const get = (obj, path) => path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);
  const fmt = (v) => {
    if (v == null) return "";
    if (Array.isArray(v)) return v.map(fmt).join("、");
    if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k}: ${fmt(x)}`).join(" / ");
    return String(v);
  };
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  document.querySelectorAll(".json-view").forEach(async (box) => {
    const cols = (box.dataset.columns || "").split(",").filter(Boolean).map((c) => {
      const [key, label] = c.split(":");
      return { key, label: label || key };
    });
    try {
      const data = await (await fetch(box.dataset.src)).json();
      const rows = box.dataset.path ? get(data, box.dataset.path) : data;
      const input = document.createElement("input");
      input.type = "search";
      input.placeholder = "絞り込み（すべての列を対象）";
      input.setAttribute("aria-label", "表の絞り込み");
      input.style.width = "100%";
      const count = document.createElement("p");
      const wrap = document.createElement("div");
      wrap.className = "table-wrap";
      const render = () => {
        const q = input.value.trim().toLowerCase();
        const shown = rows.filter((r) => !q || JSON.stringify(r).toLowerCase().includes(q));
        count.textContent = `${shown.length} / ${rows.length} 件`;
        wrap.innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${esc(c.label)}</th>`).join("")}</tr></thead><tbody>` +
          shown.map((r) => `<tr>${cols.map((c) => `<td>${esc(fmt(get(r, c.key)))}</td>`).join("")}</tr>`).join("") +
          "</tbody></table>";
      };
      input.addEventListener("input", render);
      box.append(input, count, wrap);
      render();
    } catch (e) {
      box.textContent = `読み込めませんでした（${box.dataset.src}）。リポジトリのルートで python3 -m http.server を起動して開いてください。`;
    }
  });
})();
