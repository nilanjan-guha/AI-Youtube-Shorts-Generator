// Interactive 3D Particle Galaxy & Playful 3D Card Tilt Physics
(function () {
  // 1. Top Scroll Progress Indicator
  const progressBar = document.getElementById("scrollProgress");
  if (progressBar) {
    window.addEventListener("scroll", () => {
      const scrollTop = window.scrollY || document.documentElement.scrollTop;
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docHeight > 0 ? Math.min(100, (scrollTop / docHeight) * 100) : 0;
      progressBar.style.width = `${pct}%`;
    }, { passive: true });
  }

  // 2. 60FPS 3D Particle Starfield + Neural Constellation Canvas
  const canvas = document.getElementById("scene3d");
  if (canvas && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const ctx = canvas.getContext("2d");
    let width = (canvas.width = window.innerWidth);
    let height = (canvas.height = window.innerHeight);

    let mouseX = 0;
    let mouseY = 0;
    window.addEventListener("mousemove", (e) => {
      mouseX = (e.clientX / width - 0.5) * 2;
      mouseY = (e.clientY / height - 0.5) * 2;
    }, { passive: true });

    window.addEventListener("resize", () => {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;
    });

    const PARTICLE_COUNT = 85;
    const FOV = 360;
    const particles = Array.from({ length: PARTICLE_COUNT }, () => ({
      x: (Math.random() - 0.5) * 1400,
      y: (Math.random() - 0.5) * 900,
      z: Math.random() * 700 + 80,
      size: Math.random() * 2.2 + 0.9,
      hue: Math.random() > 0.5 ? "34, 211, 238" : "168, 85, 247",
      speed: Math.random() * 0.65 + 0.25,
    }));

    function render3D() {
      ctx.clearRect(0, 0, width, height);
      const projected = [];

      for (const p of particles) {
        p.z -= p.speed;
        if (p.z <= 40) {
          p.z = 760;
          p.x = (Math.random() - 0.5) * 1400;
          p.y = (Math.random() - 0.5) * 900;
        }

        // Subtle 3D mouse parallax rotation
        const rx = p.x - mouseX * 45;
        const ry = p.y - mouseY * 35;
        const scale = FOV / p.z;
        const sx = width / 2 + rx * scale;
        const sy = height / 2 + ry * scale;

        if (sx >= -40 && sx <= width + 40 && sy >= -40 && sy <= height + 40) {
          const alpha = Math.min(0.85, (1 - p.z / 760) * 0.9);
          const radius = Math.max(0.7, p.size * scale);

          ctx.beginPath();
          ctx.arc(sx, sy, radius, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${p.hue}, ${alpha})`;
          ctx.fill();

          projected.push({ sx, sy, alpha, hue: p.hue });
        }
      }

      // Neural constellation links between nearby stars
      for (let i = 0; i < projected.length; i++) {
        for (let j = i + 1; j < projected.length; j++) {
          const dx = projected[i].sx - projected[j].sx;
          const dy = projected[i].sy - projected[j].sy;
          const distSq = dx * dx + dy * dy;
          if (distSq < 15000) {
            const lineAlpha = (1 - distSq / 15000) * 0.16;
            ctx.beginPath();
            ctx.moveTo(projected[i].sx, projected[i].sy);
            ctx.lineTo(projected[j].sx, projected[j].sy);
            ctx.strokeStyle = `rgba(99, 102, 241, ${lineAlpha})`;
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        }
      }

      requestAnimationFrame(render3D);
    }

    requestAnimationFrame(render3D);
  }

  // 3. Playful 3D Card Tilt & Glare Helper (can be re-bound after dynamic renders)
  window.bindPlayful3DTilt = function () {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    document.querySelectorAll(".motion-card").forEach((card) => {
      if (card.dataset.tiltBound === "1") return;
      card.dataset.tiltBound = "1";

      card.addEventListener("mousemove", (e) => {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const cx = rect.width / 2;
        const cy = rect.height / 2;
        const rotateX = ((y - cy) / cy) * -5.5;
        const rotateY = ((x - cx) / cx) * 5.5;

        card.style.setProperty("--mx", `${x}px`);
        card.style.setProperty("--my", `${y}px`);
        card.style.transform = `perspective(1000px) rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(2)}deg) translateY(-6px) scale(1.012)`;
      });

      card.addEventListener("mouseleave", () => {
        card.style.transform = "";
      });
    });
  };

  document.addEventListener("DOMContentLoaded", () => {
    window.bindPlayful3DTilt();
  });
})();
