/*
 * ソフトウェアテスト実践ガイド 共通スクリプト
 * JavaScript が動かない環境でも本文は読めるようにし、ここでは操作性だけを補う。
 */
(() => {
  "use strict";
  const root = document.body.dataset.root || "";

  // ---- サイドバーの開閉（スマートフォン） ----
  const toggle = document.querySelector(".nav-toggle");
  if (toggle) {
    toggle.addEventListener("click", () => {
      const open = document.body.classList.toggle("nav-open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }

  // ---- コードのコピー ----
  document.querySelectorAll("pre > code").forEach((code) => {
    const pre = code.parentElement;
    if (pre.classList.contains("mermaid") || pre.dataset.copy === "false") return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "copy-button";
    btn.textContent = "コピー";
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code.innerText);
        btn.textContent = "コピーしました";
      } catch {
        btn.textContent = "コピーできませんでした";
      }
      setTimeout(() => { btn.textContent = "コピー"; }, 2000);
    });
    pre.appendChild(btn);
  });

  // ---- チェックリスト（チェック状態をブラウザに保存） ----
  const pageId = document.body.dataset.pageId || location.pathname;
  document.querySelectorAll("ul.checklist").forEach((list, li) => {
    list.querySelectorAll(":scope > li").forEach((item, ii) => {
      if (item.querySelector("input[type=checkbox]")) return;
      const key = `stg:check:${pageId}:${li}:${ii}`;
      const box = document.createElement("input");
      box.type = "checkbox";
      box.setAttribute("aria-label", "確認済み");
      try { box.checked = localStorage.getItem(key) === "1"; } catch { /* 保存できない環境では無視 */ }
      box.addEventListener("change", () => {
        try { localStorage.setItem(key, box.checked ? "1" : "0"); } catch { /* 無視 */ }
      });
      // li は flex なので、本文を1つの要素にまとめる（まとめないと、リンクや強調ごとに別の列になり、細く折り返す）
      const body = document.createElement("span");
      body.className = "checklist-body";
      while (item.firstChild) body.appendChild(item.firstChild);
      item.append(box, body);
    });
  });

  // ---- 目次: 表示中の節を強調 ----
  const tocLinks = [...document.querySelectorAll(".toc a[href^='#']")];
  if (tocLinks.length && "IntersectionObserver" in window) {
    const byId = new Map(tocLinks.map((a) => [decodeURIComponent(a.hash.slice(1)), a]));
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (!e.isIntersecting) return;
        tocLinks.forEach((a) => a.classList.remove("is-active"));
        const a = byId.get(e.target.id);
        if (a) a.classList.add("is-active");
      });
    }, { rootMargin: "0px 0px -70% 0px" });
    byId.forEach((_, id) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });
  }
  // 狭い画面では目次を閉じた状態で始める
  const tocDetails = document.querySelector(".toc details");
  if (tocDetails && window.matchMedia("(max-width: 79.99rem)").matches) tocDetails.open = false;

  // ---- サイト内検索（search.html） ----
  const resultBox = document.getElementById("search-results");
  if (resultBox) {
    const params = new URLSearchParams(location.search);
    const q = (params.get("q") || "").trim();
    const input = document.getElementById("site-search-input");
    if (input) input.value = q;
    const status = document.getElementById("search-status");
    const normalize = (s) => s.normalize("NFKC").toLowerCase()
      // カタカナをひらがなにそろえる
      .replace(/[\u30a1-\u30f6]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
    const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    if (!q) {
      status.textContent = "検索語を入力してください。";
    } else {
      fetch(`${root}assets/search-index.json`)
        .then((r) => r.json())
        .then((index) => {
          const terms = normalize(q).split(/\s+/).filter(Boolean);
          const scored = index.map((doc) => {
            const title = normalize(doc.title);
            const heads = normalize(doc.headings.join(" "));
            const desc = normalize(doc.description);
            const text = normalize(doc.text);
            let score = 0;
            for (const t of terms) {
              const s = (title.includes(t) ? 10 : 0) + (heads.includes(t) ? 5 : 0) + (desc.includes(t) ? 3 : 0) + (text.includes(t) ? 1 : 0);
              if (s === 0) return null;
              score += s;
            }
            return { doc, score };
          }).filter(Boolean).sort((a, b) => b.score - a.score);
          status.textContent = `「${q}」の検索結果: ${scored.length} 件`;
          resultBox.innerHTML = scored.map(({ doc }) => {
            const text = doc.text;
            const pos = normalize(text).indexOf(terms[0]);
            const start = Math.max(0, pos - 40);
            const snippet = pos >= 0 ? (start > 0 ? "…" : "") + text.slice(start, start + 120) + "…" : doc.description;
            return `<li><a href="${root}${doc.url}">${escapeHtml(doc.title)}</a>` +
              `<p class="meta">${escapeHtml(doc.section)}${doc.status !== "published" ? "（作成中）" : ""}</p>` +
              `<p>${escapeHtml(snippet)}</p></li>`;
          }).join("");
        })
        .catch(() => { status.textContent = "検索用のデータを読み込めませんでした。"; });
    }
  }
})();
