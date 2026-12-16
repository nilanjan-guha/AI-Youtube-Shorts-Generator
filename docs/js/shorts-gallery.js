// Dynamic Best & Latest Shorts Gallery, Podium Leaderboard, Trending Topics, Search & Player Modal
(function () {
  let allShorts = [];
  let activeCategory = "All";
  let activeSort = "views";
  let searchQuery = "";

  const gridEl = document.getElementById("shortsGrid");
  const leaderboardEl = document.getElementById("topLeaderboard");
  const trendsBarEl = document.getElementById("trendingTopicsBar");
  const filterBtns = document.querySelectorAll(".filter-btn");
  const searchInput = document.getElementById("shortsSearch");
  const sortSelect = document.getElementById("shortsSort");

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

  function renderLeaderboard(topThree) {
    if (!leaderboardEl || !topThree.length) return;
    const medals = ["🥇", "🥈", "🥉"];
    leaderboardEl.innerHTML = "";

    topThree.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = "podium-card motion-card";
      card.innerHTML = `
        <div class="podium-medal">${medals[idx] || "🔥"}</div>
        <div class="podium-info">
          <h4>${escapeHtml(item.title)}</h4>
          <div class="podium-stats">👁️ ${Number(item.views || 0).toLocaleString()} views &nbsp;&bull;&nbsp; 👍 ${Number(item.likes || 0).toLocaleString()} &nbsp;&bull;&nbsp; <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()" style="text-decoration: underline;">Watch YT &rarr;</a></div>
        </div>
      `;
      card.addEventListener("click", () => openModal(item));
      leaderboardEl.appendChild(card);
    });
  }

  function renderTrendingTopics(topics) {
    if (!trendsBarEl || !topics || !topics.length) return;
    const chipsHtml = topics
      .slice(0, 10)
      .map((t) => `<button type="button" class="trend-chip" data-topic="${escapeHtml(t)}">🔥 ${escapeHtml(t)}</button>`)
      .join("");
    trendsBarEl.innerHTML = `<span style="font-size: 0.78rem; font-weight: 700; color: var(--accent-cyan); margin-right: 4px;">TRENDING TOPICS:</span>${chipsHtml}`;

    trendsBarEl.querySelectorAll(".trend-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const kw = chip.dataset.topic || "";
        if (searchInput) {
          searchInput.value = kw.split(" ")[0];
          searchQuery = searchInput.value.toLowerCase();
          renderShorts();
        }
      });
    });
  }

  function renderShorts() {
    if (!gridEl) return;

    let filtered = allShorts.filter((item) => {
      const catOk =
        activeCategory === "All" ||
        (activeCategory === "Latest" ? Boolean(item.is_latest) : item.category === activeCategory);
      const qOk =
        !searchQuery ||
        item.title.toLowerCase().includes(searchQuery) ||
        item.category.toLowerCase().includes(searchQuery);
      return catOk && qOk;
    });

    if (activeSort === "views") {
      filtered = [...filtered].sort((a, b) => (b.views || 0) - (a.views || 0) || (b.likes || 0) - (a.likes || 0));
    } else if (activeSort === "latest") {
      filtered = [...filtered].sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
    }

    if (!filtered.length) {
      gridEl.innerHTML =
        '<p style="color: var(--text-muted); grid-column: 1 / -1; text-align: center; padding: 28px 0;">No Shorts match this filter right now. Try selecting "All" or clearing search.</p>';
      return;
    }

    gridEl.innerHTML = "";
    filtered.forEach((item, idx) => {
      const card = document.createElement("article");
      card.className = "short-card motion-card";
      const badgeLabel = item.is_latest ? "NEW DROP" : `#${idx + 1} TOP`;
      card.innerHTML = `
        <div class="short-thumb" role="button" tabindex="0" aria-label="Play ${escapeHtml(item.title)}">
          <img src="${escapeHtml(item.thumb_url)}" alt="${escapeHtml(item.title)}" loading="lazy" />
          <div class="play-badge">
            <div class="play-circle">&#9658;</div>
          </div>
          <span class="rank-badge">${badgeLabel}</span>
          <span class="cat-badge">${escapeHtml(item.category)}</span>
        </div>
        <div class="short-content">
          <h3 class="short-title">${escapeHtml(item.title)}</h3>
          <div class="short-meta">
            <span>👁️ ${Number(item.views || 0).toLocaleString()} &nbsp;·&nbsp; 👍 ${Number(item.likes || 0).toLocaleString()}</span>
            <a class="watch-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">Open YT &rarr;</a>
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

    if (window.bindPlayful3DTilt) {
      window.bindPlayful3DTilt();
    }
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

  if (sortSelect) {
    sortSelect.addEventListener("change", (e) => {
      activeSort = e.target.value || "views";
      renderShorts();
    });
  }

  async function initGallery() {
    try {
      const res = await fetch(`./data/shorts.json?v=${Date.now()}`);
      if (!res.ok) throw new Error("Failed to load shorts.json");
      const data = await res.json();

      const ch = data.channel || {};
      allShorts = data.shorts || [];

      const subsEl = document.getElementById("statSubs");
      const viewsEl = document.getElementById("statViews");
      const vidsEl = document.getElementById("statVideos");
      const updatedEl = document.getElementById("statsUpdatedAt");
      const countBadgeEl = document.getElementById("loadedShortsCount");

      if (window.animateCounter) {
        window.animateCounter(subsEl, ch.subscribers || 0);
        window.animateCounter(viewsEl, ch.total_views || 0);
        window.animateCounter(vidsEl, ch.video_count || 0);
      }
      if (updatedEl && ch.updated_at) {
        updatedEl.textContent = `Live Sync: ${ch.updated_at}`;
      }
      if (countBadgeEl) {
        countBadgeEl.textContent = `${allShorts.length} Best & Latest Shorts Loaded`;
      }

      if (allShorts.length > 0) {
        const sortedTop = [...allShorts].sort((a, b) => (b.views || 0) - (a.views || 0));
        renderLeaderboard(sortedTop.slice(0, 3));

        const featuredEl = document.getElementById("featuredBestShort");
        if (featuredEl) {
          const top = sortedTop[0];
          featuredEl.href = top.url;
          featuredEl.textContent = `Watch #1 Viral Short (${top.views} views): "${top.title.slice(0, 42)}..."`;
        }
      }

      renderTrendingTopics(data.trending_topics || []);
      renderShorts();
    } catch (err) {
      if (gridEl) {
        gridEl.innerHTML =
          '<p style="color: var(--text-muted);">Visit <a href="https://www.youtube.com/@ByteWaveDaily" target="_blank" rel="noopener noreferrer" style="color: var(--accent-cyan);">@ByteWaveDaily</a> on YouTube to watch all latest Shorts.</p>';
      }
    }
  }

  document.addEventListener("DOMContentLoaded", initGallery);
})();
