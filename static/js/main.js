/* ==========================================================================
   Vision IIT Foundation School — Public Animations & Interactions
   Uses lightweight vanilla JS + IntersectionObserver and respects
   prefers-reduced-motion at every step.
   ========================================================================== */

(function () {
  "use strict";

  const reducedMotion =
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Enable scroll reveal CSS only once JS is active and motion is allowed
  if (!reducedMotion && !document.documentElement.classList.contains("no-animations")) {
    document.documentElement.classList.add("js-ready");
  }

  // 1. Page loader (runs once per browser tab visit using sessionStorage)
  const loader = document.getElementById("page-loader");
  if (loader && document.documentElement.classList.contains("loader-active")) {
    sessionStorage.setItem("vision_loader_shown", "1");
    window.setTimeout(function () {
      loader.classList.add("is-done");
      document.documentElement.classList.remove("loader-active");
    }, 1500);
  }

  // 2. Mobile Navbar Toggle
  const navToggle = document.getElementById("nav-toggle");
  const navLinks = document.getElementById("nav-links");
  if (navToggle && navLinks) {
    navToggle.addEventListener("click", function () {
      const open = navLinks.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(open));
    });
    navLinks.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        navLinks.classList.remove("open");
        navToggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  // 3. Cartoon Owl Mascot tap / hover excitement + star burst + cheering quotes
  const mascotBtn = document.getElementById("school-mascot");
  const mascotBubble = document.getElementById("mascot-bubble");
  const mascotBurst = document.getElementById("mascot-burst");
  if (mascotBtn) {
    const defaultMsg = mascotBubble ? (mascotBubble.dataset.default || mascotBubble.textContent) : "";
    const mascotQuotes = [
      defaultMsg,
      "Keep asking why! Curious minds grow big!",
      "Admissions open for Grades 1–10 at Sattenapalle!",
      "Every day is a great day to learn something new!",
    ];
    let quoteIdx = 0;

    mascotBtn.addEventListener("click", function () {
      mascotBtn.classList.remove("is-excited");
      void mascotBtn.offsetWidth; // restart CSS animation on tap
      mascotBtn.classList.add("is-excited");

      if (mascotBubble) {
        quoteIdx = (quoteIdx + 1) % mascotQuotes.length;
        mascotBubble.textContent = mascotQuotes[quoteIdx];
      }

      if (mascotBurst && !reducedMotion) {
        const icons = ["★", "✦", "♥", "♪"];
        const colors = ["#FFC93C", "#FF7A8A", "#4FC3F7", "#4CAF50"];
        for (let i = 0; i < 6; i++) {
          const star = document.createElement("span");
          star.className = "mascot-star";
          star.textContent = icons[i % icons.length];
          star.style.color = colors[i % colors.length];
          star.style.setProperty("--bx", (Math.random() * 110 - 55).toFixed(0) + "px");
          star.style.setProperty("--by", (-35 - Math.random() * 55).toFixed(0) + "px");
          mascotBurst.appendChild(star);
          window.setTimeout(function () {
            star.remove();
          }, 950);
        }
      }
    });
  }

  // 3b. Gentle Mouse Parallax on Hero Floating Doodles
  const heroSection = document.getElementById("home");
  const floatingShapes = document.querySelectorAll(".floating-shapes .shape");
  if (heroSection && floatingShapes.length && !reducedMotion) {
    let parallaxRaf = null;
    heroSection.addEventListener("mousemove", function (event) {
      if (parallaxRaf) return;
      parallaxRaf = window.requestAnimationFrame(function () {
        const rect = heroSection.getBoundingClientRect();
        const nx = (event.clientX - rect.left) / Math.max(rect.width, 1) - 0.5;
        const ny = (event.clientY - rect.top) / Math.max(rect.height, 1) - 0.5;
        floatingShapes.forEach(function (el) {
          const depth = parseFloat(el.dataset.depth || "16");
          el.style.marginLeft = (nx * depth).toFixed(1) + "px";
          el.style.marginTop = (ny * depth).toFixed(1) + "px";
        });
        parallaxRaf = null;
      });
    });
  }

  // 4. Click Ripple on Buttons & Nav Links
  document.addEventListener("click", function (event) {
    if (reducedMotion) return;
    const target = event.target.closest(".ripple-btn");
    if (!target) return;

    const rect = target.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height);
    const circle = document.createElement("span");
    circle.className = "ripple-circle";
    circle.style.width = size + "px";
    circle.style.height = size + "px";
    circle.style.left = event.clientX - rect.left - size / 2 + "px";
    circle.style.top = event.clientY - rect.top - size / 2 + "px";
    target.appendChild(circle);
    window.setTimeout(function () {
      circle.remove();
    }, 600);
  });

  // 5. Confetti Burst Helper for Top 3 Toppers
  function spawnConfetti(card) {
    if (reducedMotion || card.dataset.confettiFired === "1") return;
    const layer = card.querySelector(".topper-confetti-layer");
    if (!layer) return;

    card.dataset.confettiFired = "1";
    const colors = ["#FFC93C", "#4CAF50", "#4FC3F7", "#FF7A8A"];
    for (let i = 0; i < 16; i++) {
      const piece = document.createElement("span");
      piece.className = "confetti-piece";
      piece.style.background = colors[i % colors.length];
      piece.style.setProperty("--tx", (Math.random() * 180 - 90).toFixed(0) + "px");
      piece.style.setProperty("--ty", (Math.random() * 140 + 40).toFixed(0) + "px");
      piece.style.animationDelay = (i * 25) + "ms";
      layer.appendChild(piece);
      window.setTimeout(function () {
        piece.remove();
      }, 1500);
    }
  }

  // 6. Scroll Reveal with Staggered Card Grids & Topper Confetti
  function applyStaggerDelays() {
    document.querySelectorAll(".stagger-grid").forEach(function (grid) {
      grid.querySelectorAll(".reveal-card").forEach(function (card, idx) {
        card.style.transitionDelay = Math.min(idx * 75, 450) + "ms";
      });
    });
  }
  applyStaggerDelays();

  if ("IntersectionObserver" in window && !reducedMotion) {
    const revealObserver = new IntersectionObserver(
      function (entries, observer) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          if (entry.target.classList.contains("top-three")) {
            spawnConfetti(entry.target);
          }
          observer.unobserve(entry.target);
        });
      },
      { threshold: 0.14 }
    );

    document.querySelectorAll(".reveal-section, .reveal-card").forEach(function (el) {
      revealObserver.observe(el);
    });
  } else {
    document.querySelectorAll(".reveal-section, .reveal-card").forEach(function (el) {
      el.classList.add("is-visible");
    });
  }

  // 7. Animated Counters (Years of Excellence, Teachers, Students, Toppers)
  function animateCounter(el) {
    const target = parseInt(el.dataset.target || "0", 10);
    if (reducedMotion || target <= 0) {
      el.textContent = String(target);
      return;
    }
    const duration = 1100;
    const start = performance.now();
    function step(now) {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = String(Math.round(target * eased));
      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        el.textContent = String(target);
        const card = el.closest(".stat-card");
        if (card) card.classList.add("counted");
      }
    }
    requestAnimationFrame(step);
  }

  const statNumbers = document.querySelectorAll(".stat-number");
  if ("IntersectionObserver" in window && !reducedMotion) {
    const counterObserver = new IntersectionObserver(
      function (entries, observer) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          animateCounter(entry.target);
          observer.unobserve(entry.target);
        });
      },
      { threshold: 0.35 }
    );
    statNumbers.forEach(function (num) {
      counterObserver.observe(num);
    });
  } else {
    statNumbers.forEach(function (num) {
      num.textContent = num.dataset.target || "0";
    });
  }

  // 8. Events Vertical Timeline Draw + Admissions Steps Light-Up on Scroll
  const timeline = document.getElementById("events-timeline");
  const timelineFill = document.getElementById("timeline-line-fill");
  const applySteps = document.querySelectorAll(".apply-step");
  const backToTopBtn = document.getElementById("back-to-top");
  const scrollProgress = document.getElementById("scroll-progress");
  const navSectionLinks = Array.from(document.querySelectorAll(".nav-links a[href^='#']"));
  const trackedSections = navSectionLinks
    .map(function (a) { return document.querySelector(a.getAttribute("href")); })
    .filter(Boolean);

  function updateScrollEffects() {
    const winH = window.innerHeight;

    if (scrollProgress) {
      const docHeight = Math.max(document.documentElement.scrollHeight - winH, 1);
      const pct = Math.min(Math.max(window.scrollY / docHeight, 0), 1);
      scrollProgress.style.transform = "scaleX(" + pct.toFixed(4) + ")";
    }

    let activeId = "home";
    trackedSections.forEach(function (sec) {
      if (sec.getBoundingClientRect().top <= winH * 0.35) {
        activeId = sec.id;
      }
    });
    navSectionLinks.forEach(function (link) {
      link.classList.toggle("is-active", link.getAttribute("href") === "#" + activeId);
    });

    if (timeline && timelineFill) {
      const rect = timeline.getBoundingClientRect();
      const total = Math.max(rect.height, 1);
      const visible = Math.min(Math.max(winH * 0.72 - rect.top, 0), total);
      timelineFill.style.height = Math.round((visible / total) * 100) + "%";
    }

    applySteps.forEach(function (step) {
      const r = step.getBoundingClientRect();
      if (r.top < winH * 0.85) {
        step.classList.add("lit");
      }
    });

    if (backToTopBtn) {
      if (window.scrollY > 420) {
        backToTopBtn.hidden = false;
      } else {
        backToTopBtn.hidden = true;
        backToTopBtn.classList.remove("launching");
      }
    }
  }

  window.addEventListener("scroll", updateScrollEffects, { passive: true });
  updateScrollEffects();

  // 9. Back-to-Top Rocket Launch
  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", function () {
      if (!reducedMotion) {
        backToTopBtn.classList.add("launching");
      }
      window.scrollTo({
        top: 0,
        behavior: reducedMotion ? "auto" : "smooth",
      });
    });
  }

  // 10. Toppers Dynamic Class/Year Filtering (uses /api/toppers)
  const classSelect = document.getElementById("topper-class");
  const yearSelect = document.getElementById("topper-year");
  const toppersGrid = document.getElementById("toppers-grid");

  function buildTopperCard(t, idx) {
    const card = document.createElement("article");
    card.className = "topper-card reveal-card is-visible" + (t.rank <= 3 ? " top-three" : "");
    card.dataset.rank = String(t.rank);
    card.style.transitionDelay = Math.min(idx * 75, 450) + "ms";

    const confettiLayer = document.createElement("div");
    confettiLayer.className = "topper-confetti-layer";
    confettiLayer.setAttribute("aria-hidden", "true");

    const badge = document.createElement("div");
    badge.className = "trophy-badge";
    badge.setAttribute("aria-hidden", "true");
    badge.innerHTML =
      '<svg viewBox="0 0 36 36" width="30" height="30" class="trophy-svg">' +
      '<path d="M10 6h16v8a8 8 0 0 1-16 0V6z" fill="#FFC93C" stroke="#1F3A93" stroke-width="2"/>' +
      '<path d="M10 9H6a3 3 0 0 0 0 6h4M26 9h4a3 3 0 0 1 0 6h-4" fill="none" stroke="#FFC93C" stroke-width="2.5"/>' +
      '<rect x="15" y="22" width="6" height="6" fill="#1F3A93"/>' +
      '<rect x="11" y="28" width="14" height="4" rx="2" fill="#1F3A93"/></svg>';
    if (t.rank <= 3) {
      const rankPill = document.createElement("span");
      rankPill.className = "rank-pill";
      rankPill.textContent = "#" + t.rank;
      badge.appendChild(rankPill);
    }

    const img = document.createElement("img");
    img.src = t.photo_url;
    img.alt = t.name;
    img.className = "topper-photo";

    const nameEl = document.createElement("h3");
    nameEl.textContent = t.name;

    const metaEl = document.createElement("p");
    metaEl.className = "topper-meta";
    metaEl.textContent = "Class " + t.class_name + " • Section " + t.section + " • " + t.year;

    const statsEl = document.createElement("div");
    statsEl.className = "topper-stats";
    const rollSpan = document.createElement("span");
    rollSpan.textContent = "Roll: " + t.roll_number;
    const marksStrong = document.createElement("strong");
    marksStrong.textContent = "Marks: " + t.marks;
    statsEl.append(rollSpan, marksStrong);

    card.append(confettiLayer, badge, img, nameEl, metaEl, statsEl);
    return card;
  }

  async function refreshToppers() {
    if (!classSelect || !yearSelect || !toppersGrid) return;
    const params = new URLSearchParams({
      class_name: classSelect.value,
      year: yearSelect.value,
    });
    try {
      const res = await fetch("/api/toppers?" + params.toString());
      if (!res.ok) return;
      const data = await res.json();
      toppersGrid.innerHTML = "";
      if (!data.toppers || data.toppers.length === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-note";
        empty.textContent = "No toppers recorded for this selection yet.";
        toppersGrid.appendChild(empty);
        return;
      }
      data.toppers.forEach(function (t, idx) {
        const card = buildTopperCard(t, idx);
        toppersGrid.appendChild(card);
        if (t.rank <= 3) {
          spawnConfetti(card);
        }
      });
    } catch (_err) {
      // Fallback gracefully if fetch fails
    }
  }

  if (classSelect && yearSelect) {
    classSelect.addEventListener("change", refreshToppers);
    yearSelect.addEventListener("change", refreshToppers);
  }

  // 11. Gallery Lightbox with Arrow Navigation
  const lightbox = document.getElementById("gallery-lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxCaption = document.getElementById("lightbox-caption");
  const lightboxClose = document.getElementById("lightbox-close");
  const lightboxPrev = document.getElementById("lightbox-prev");
  const lightboxNext = document.getElementById("lightbox-next");
  const galleryItems = Array.from(document.querySelectorAll(".gallery-item"));
  let currentIndex = 0;

  function showLightbox(index) {
    if (!lightbox || galleryItems.length === 0) return;
    currentIndex = (index + galleryItems.length) % galleryItems.length;
    const item = galleryItems[currentIndex];
    lightboxImg.src = item.dataset.src || "";
    lightboxImg.alt = item.dataset.caption || "School photo";
    lightboxCaption.textContent = item.dataset.caption || "";
    lightbox.hidden = false;
  }

  function closeLightbox() {
    if (lightbox) {
      lightbox.hidden = true;
    }
  }

  galleryItems.forEach(function (item, idx) {
    item.addEventListener("click", function () {
      showLightbox(idx);
    });
  });

  if (lightboxClose) lightboxClose.addEventListener("click", closeLightbox);
  if (lightboxPrev) {
    lightboxPrev.addEventListener("click", function () {
      showLightbox(currentIndex - 1);
    });
  }
  if (lightboxNext) {
    lightboxNext.addEventListener("click", function () {
      showLightbox(currentIndex + 1);
    });
  }
  if (lightbox) {
    lightbox.addEventListener("click", function (event) {
      if (event.target === lightbox) closeLightbox();
    });
    document.addEventListener("keydown", function (event) {
      if (lightbox.hidden) return;
      if (event.key === "Escape") closeLightbox();
      if (event.key === "ArrowLeft") showLightbox(currentIndex - 1);
      if (event.key === "ArrowRight") showLightbox(currentIndex + 1);
    });
  }

  // 12. Contact Form AJAX Submit + Paper Plane Fly Animation
  const contactForm = document.getElementById("contact-form");
  const contactCard = document.getElementById("contact-form-card");
  const contactStatus = document.getElementById("contact-status");

  if (contactForm && contactCard && contactStatus) {
    contactForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      contactStatus.textContent = "Sending...";
      contactStatus.className = "form-status";

      try {
        const formData = new FormData(contactForm);
        const res = await fetch(contactForm.action, {
          method: "POST",
          headers: { "X-Requested-With": "XMLHttpRequest" },
          body: formData,
        });
        const data = await res.json();

        if (res.ok && data.ok) {
          contactStatus.textContent = data.message;
          contactStatus.className = "form-status ok";
          contactForm.reset();
          contactCard.classList.remove("sent");
          void contactCard.offsetWidth;
          contactCard.classList.add("sent");
        } else {
          const firstField = data.errors ? Object.values(data.errors)[0] : null;
          contactStatus.textContent =
            (firstField && firstField[0]) || "Please fill out all required fields validly.";
          contactStatus.className = "form-status err";
        }
      } catch (_err) {
        contactStatus.textContent = "Could not send right now. Please try again.";
        contactStatus.className = "form-status err";
      }
    });
  }

  // 13. Public Fee Receipt Lookup
  const feeForm = document.getElementById("fee-lookup-form");
  const feeStatus = document.getElementById("fee-lookup-status");
  const feeResults = document.getElementById("fee-lookup-results");

  function renderFeeResults(data) {
    if (!feeResults) return;
    feeResults.classList.add("is-visible");
    feeResults.innerHTML = "";

    const heading = document.createElement("h3");
    heading.textContent = data.student.name + " (" + data.student.admission_no + ")";

    const sub = document.createElement("p");
    sub.className = "fee-hint";
    sub.textContent =
      "Class " + data.student.class_name + " - " + data.student.section +
      " • Academic Year " + data.student.academic_year;

    const pills = document.createElement("div");
    pills.className = "fee-summary-pills";
    [
      ["Annual Fee: ", "₹" + data.student.annual_fee],
      ["Paid: ", "₹" + data.student.total_paid],
      ["Balance Due: ", "₹" + data.student.balance_due],
    ].forEach(function (pair) {
      const pill = document.createElement("div");
      pill.className = "fee-pill";
      const label = document.createElement("span");
      label.textContent = pair[0];
      const val = document.createElement("strong");
      val.textContent = pair[1];
      pill.append(label, val);
      pills.appendChild(pill);
    });

    feeResults.append(heading, sub, pills);

    if (!data.receipts || data.receipts.length === 0) {
      const none = document.createElement("p");
      none.className = "fee-empty-note";
      none.textContent = "No fee receipts issued yet for this student.";
      feeResults.appendChild(none);
      return;
    }

    const list = document.createElement("div");
    list.className = "receipt-list";
    data.receipts.forEach(function (r) {
      const item = document.createElement("div");
      item.className = "receipt-list-item";

      const info = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = r.receipt_no + " — ₹" + r.total_paid;
      const meta = document.createElement("div");
      meta.className = "fee-hint";
      meta.textContent = r.fee_term + " • " + r.payment_date + " • " + r.payment_mode;
      info.append(title, meta);

      const link = document.createElement("a");
      link.href = r.print_url;
      link.className = "btn btn-primary ripple-btn";
      link.textContent = "View / Print";

      item.append(info, link);
      list.appendChild(item);
    });
    feeResults.appendChild(list);
  }

  if (feeForm && feeStatus) {
    feeForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      feeStatus.textContent = "Checking records...";
      feeStatus.className = "form-status";

      try {
        const res = await fetch(feeForm.action, {
          method: "POST",
          headers: { "X-Requested-With": "XMLHttpRequest" },
          body: new FormData(feeForm),
        });
        const contentType = res.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
          feeStatus.textContent = "Session refreshed needed — please reload the page and try again.";
          feeStatus.className = "form-status err";
          return;
        }
        const data = await res.json();
        if (res.ok && data.ok) {
          feeStatus.textContent = "Verified! Receipts loaded below.";
          feeStatus.className = "form-status ok";
          renderFeeResults(data);
        } else {
          feeStatus.textContent = data.message || "Could not verify details.";
          feeStatus.className = "form-status err";
        }
      } catch (_err) {
        feeStatus.textContent = "Lookup failed. Please try again.";
        feeStatus.className = "form-status err";
      }
    });
  }
})();
