// Dynamic Best & Latest Shorts Gallery, Podium, Tag Search, Randomizer, Pagination & Share Tools
(function () {
  const PAGE_SIZE = 18;
  let allShorts = [];
  let activeCategory = "All";
  let activeSort = "views";
  let searchQuery = "";
  let visibleCount = PAGE_SIZE;

  const gridEl = document.getElementById("shortsGrid");
  const leaderboardEl = document.getElementById("topLeaderboard");
  const trendsBarEl = document.getElementById("trendingTopicsBar");
  const filterBtns = document.querySelectorAll(".filter-btn");
  const searchInput = document.getElementById("shortsSearch");
  const sortSelect = document.getElementById("shortsSort");
  const loadMoreBtn = document.getElementById("loadMoreBtn");
  const surpriseBtn = document.getElementById("surpriseShortBtn");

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

  function updateTabCounts() {
    filterBtns.forEach((btn) => {
      const cat = btn.dataset.category || "";
      const baseLabel = btn.dataset.baseLabel || btn.textContent.replace(/\s*\(\d+\)$/, "").trim();
      btn.dataset.baseLabel = baseLabel;

      let count = 0;
      if (cat === "All") {
        count = allShorts.length;
      } else if (cat === "Top Viral") {
        count = allShorts.filter((s) => (s.views || 0) >= 2).length;
      } else if (cat === "Latest") {
        count = allShorts.filter((s) => Boolean(s.is_latest)).length;
      } else {
        count = allShorts.filter((s) => s.category === cat).length;
      }
      btn.textContent = `${baseLabel} (${count})`;
    });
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
      .slice(0, 12)
      .map((t) => `<button type="button" class="trend-chip" data-topic="${escapeHtml(t)}">🔥 ${escapeHtml(t)}</button>`)
      .join("");
    trendsBarEl.innerHTML = `<span style="font-size: 0.78rem; font-weight: 700; color: var(--accent-cyan); margin-right: 4px;">TRENDING AI TOPICS:</span>${chipsHtml}`;

    trendsBarEl.querySelectorAll(".trend-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const kw = chip.dataset.topic || "";
        if (searchInput) {
          searchInput.value = kw.split(" ")[0];
          searchQuery = searchInput.value.toLowerCase();
          visibleCount = PAGE_SIZE;
          renderShorts();
        }
      });
    });
  }

  function renderShorts() {
    if (!gridEl) return;

    let filtered = allShorts.filter((item) => {
      let catOk = true;
      if (activeCategory === "Top Viral") {
        catOk = (item.views || 0) >= 2;
      } else if (activeCategory === "Latest") {
        catOk = Boolean(item.is_latest);
      } else if (activeCategory !== "All") {
        catOk = item.category === activeCategory;
      }

      const tagsStr = Array.isArray(item.tags) ? item.tags.join(" ").toLowerCase() : "";
      const qOk =
        !searchQuery ||
        item.title.toLowerCase().includes(searchQuery) ||
        item.category.toLowerCase().includes(searchQuery) ||
        tagsStr.includes(searchQuery);
      return catOk && qOk;
    });

    if (activeSort === "views") {
      filtered = [...filtered].sort((a, b) => (b.views || 0) - (a.views || 0) || (b.likes || 0) - (a.likes || 0));
    } else if (activeSort === "likes") {
      filtered = [...filtered].sort((a, b) => (b.likes || 0) - (a.likes || 0) || (b.views || 0) - (a.views || 0));
    } else if (activeSort === "latest") {
      filtered = [...filtered].sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
    }

    if (!filtered.length) {
      gridEl.innerHTML =
        '<p style="color: var(--text-muted); grid-column: 1 / -1; text-align: center; padding: 28px 0;">No Shorts match this filter right now. Try selecting "All" or clearing search.</p>';
      if (loadMoreBtn) loadMoreBtn.style.display = "none";
      return;
    }

    const sliceToShow = filtered.slice(0, visibleCount);
    gridEl.innerHTML = "";

    sliceToShow.forEach((item, idx) => {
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

    if (loadMoreBtn) {
      if (visibleCount < filtered.length) {
        loadMoreBtn.style.display = "inline-flex";
        loadMoreBtn.textContent = `Load More Shorts (${filtered.length - visibleCount} remaining) ↓`;
      } else {
        loadMoreBtn.style.display = "none";
      }
    }

    if (window.bindPlayful3DTilt) {
      window.bindPlayful3DTilt();
    }
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      filterBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeCategory = btn.dataset.category || "All";
      visibleCount = PAGE_SIZE;
      renderShorts();
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      searchQuery = (e.target.value || "").trim().toLowerCase();
      visibleCount = PAGE_SIZE;
      renderShorts();
    });
  }

  if (sortSelect) {
    sortSelect.addEventListener("change", (e) => {
      activeSort = e.target.value || "views";
      visibleCount = PAGE_SIZE;
      renderShorts();
    });
  }

  if (loadMoreBtn) {
    loadMoreBtn.addEventListener("click", () => {
      visibleCount += PAGE_SIZE;
      renderShorts();
    });
  }

  if (surpriseBtn) {
    surpriseBtn.addEventListener("click", () => {
      if (!allShorts.length) return;
      const pool = allShorts.slice(0, 30);
      const pick = pool[Math.floor(Math.random() * pool.length)];
      openModal(pick);
    });
  }

  function setupShareButtons(siteUrl) {
    const shareText = encodeURIComponent("🤯 Check out ByteWave AI — mind-bending AI, Quantum Physics, Space & Future Tech Shorts! 🚀");
    const encUrl = encodeURIComponent(siteUrl);

    const copyBtn = document.getElementById("copySiteBtn");
    const tgBtn = document.getElementById("shareTelegramBtn");
    const waBtn = document.getElementById("shareWhatsappBtn");
    const xBtn = document.getElementById("shareXBtn");

    if (tgBtn) tgBtn.href = `https://t.me/share/url?url=${encUrl}&text=${shareText}`;
    if (waBtn) waBtn.href = `https://api.whatsapp.com/send?text=${shareText}%20${encUrl}`;
    if (xBtn) xBtn.href = `https://twitter.com/intent/tweet?text=${shareText}&url=${encUrl}&hashtags=AI,Quantum,FutureTech,Shorts`;

    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(siteUrl);
          copyBtn.textContent = "✅ Link Copied!";
          setTimeout(() => { copyBtn.textContent = "🔗 Copy Website Link"; }, 2200);
        } catch {
          copyBtn.textContent = siteUrl;
        }
      });
    }
  }

  async function initGallery() {
    const defaultSiteUrl = window.location.href.split("#")[0];
    setupShareButtons(defaultSiteUrl);

    try {
      const res = await fetch(`./data/shorts.json?v=${Date.now()}`);
      if (!res.ok) throw new Error("Failed to load shorts.json");
      const data = await res.json();

      const ch = data.channel || {};
      allShorts = data.shorts || [];

      if (ch.website_url) {
        setupShareButtons(ch.website_url);
      }

      const subsEl = document.getElementById("statSubs");
      const viewsEl = document.getElementById("statViews");
      const vidsEl = document.getElementById("statVideos");
      const updatedEl = document.getElementById("statsUpdatedAt");
      const countBadgeEl = document.getElementById("loadedShortsCount");
      const aiPatternEl = document.getElementById("aiWinningPatternText");

      if (window.animateCounter) {
        window.animateCounter(subsEl, ch.subscribers || 0);
        window.animateCounter(viewsEl, ch.total_views || 0);
        window.animateCounter(vidsEl, ch.video_count || 0);
      }
      if (updatedEl && ch.updated_at) {
        updatedEl.textContent = `Live Sync: ${ch.updated_at}`;
      }
      if (countBadgeEl) {
        countBadgeEl.textContent = `${allShorts.length} Best & Latest Shorts synced across 5 categories`;
      }
      if (aiPatternEl && data.winning_patterns) {
        aiPatternEl.textContent = data.winning_patterns;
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

      updateTabCounts();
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
