// Dynamic Best Shorts Gallery, Filtering, Search & Embedded Modal Player
(function () {
  let allShorts = [];
  let activeCategory = "All";
  let searchQuery = "";

  const gridEl = document.getElementById("shortsGrid");
  const filterBtns = document.querySelectorAll(".filter-btn");
  const searchInput = document.getElementById("shortsSearch");

  const modal = document.getElementById("videoModal");
  const modalTitle = document.getElementById("modalVideoTitle");
  const modalIframe = document.getElementById("modalVideoFrame");
  const modalYtLink = document.getElementById("modalYtLink");
  const modalClose = document.getElementById("modalCloseBtn");

  function openModal(shortItem) {
    if (!modal || !modalIframe) return;
    modalTitle.textContent = shortItem.title;
    modalIframe.src = `${shortItem.embed_url}?autoplay=1&rel=0`;
    modalYtLink.href = shortItem.url;
    modal.classList.add("open");
    document.body.style.overflow = "hidden";
  }

  function closeModal() {
    if (!modal || !modalIframe) return;
    modal.classList.remove("open");
    modalIframe.src = "";
    document.body.style.overflow = "";
  }

  if (modalClose) modalClose.addEventListener("click", closeModal);
  if (modal) {
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderShorts() {
    if (!gridEl) return;

    const filtered = allShorts.filter((item) => {
      const catOk =
        activeCategory === "All" ||
        (activeCategory === "Latest" ? Boolean(item.is_latest) : item.category === activeCategory);
      const qOk =
        !searchQuery ||
        item.title.toLowerCase().includes(searchQuery) ||
        item.category.toLowerCase().includes(searchQuery);
      return catOk && qOk;
    });

    if (!filtered.length) {
      gridEl.innerHTML =
        '<p style="color: var(--text-muted); grid-column: 1 / -1; text-align: center; padding: 28px 0;">No Shorts match this filter right now. Try selecting "All".</p>';
      return;
    }

    gridEl.innerHTML = "";
    filtered.forEach((item, idx) => {
      const card = document.createElement("article");
      card.className = "short-card motion-card";
      card.innerHTML = `
        <div class="short-thumb" role="button" tabindex="0" aria-label="Play ${escapeHtml(item.title)}">
          <img src="${escapeHtml(item.thumb_url)}" alt="${escapeHtml(item.title)}" loading="lazy" />
          <div class="play-badge">
            <div class="play-circle">&#9658;</div>
          </div>
          <span class="rank-badge">#${idx + 1} TOP</span>
          <span class="cat-badge">${escapeHtml(item.category)}</span>
        </div>
        <div class="short-content">
          <h3 class="short-title">${escapeHtml(item.title)}</h3>
          <div class="short-meta">
            <span>👁️ ${Number(item.views || 0).toLocaleString()} &nbsp;·&nbsp; 👍 ${Number(item.likes || 0).toLocaleString()}</span>
            <a class="watch-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener">Watch on YT &rarr;</a>
          </div>
        </div>
      `;

      const thumb = card.querySelector(".short-thumb");
      thumb.addEventListener("click", () => openModal(item));
      thumb.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openModal(item);
        }
      });

      gridEl.appendChild(card);
    });
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      filterBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeCategory = btn.dataset.category || "All";
      renderShorts();
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      searchQuery = (e.target.value || "").trim().toLowerCase();
      renderShorts();
    });
  }

  async function initGallery() {
    try {
      const res = await fetch("./data/shorts.json");
      if (!res.ok) throw new Error("Failed to load shorts.json");
      const data = await res.json();

      const ch = data.channel || {};
      allShorts = data.shorts || [];

      const subsEl = document.getElementById("statSubs");
      const viewsEl = document.getElementById("statViews");
      const vidsEl = document.getElementById("statVideos");
      const updatedEl = document.getElementById("statsUpdatedAt");

      if (window.animateCounter) {
        window.animateCounter(subsEl, ch.subscribers || 0);
        window.animateCounter(viewsEl, ch.total_views || 0);
        window.animateCounter(vidsEl, ch.video_count || 0);
      }
      if (updatedEl && ch.updated_at) {
        updatedEl.textContent = `Synced: ${ch.updated_at}`;
      }

      // Highlight top featured best short link if available
      if (allShorts.length > 0) {
        const featuredEl = document.getElementById("featuredBestShort");
        if (featuredEl) {
          const top = allShorts[0];
          featuredEl.href = top.url;
          featuredEl.textContent = `Watch #1 Top Short: "${top.title.slice(0, 42)}..."`;
        }
      }

      renderShorts();
    } catch (err) {
      if (gridEl) {
        gridEl.innerHTML =
          '<p style="color: var(--text-muted);">Visit <a href="https://www.youtube.com/@ByteWaveDaily" target="_blank" style="color: var(--accent-cyan);">@ByteWaveDaily</a> on YouTube to watch all latest Shorts.</p>';
      }
    }
  }

  document.addEventListener("DOMContentLoaded", initGallery);
})();
