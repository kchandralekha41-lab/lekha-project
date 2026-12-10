window.FINDORA = {
  state: {
    user: null,
    categories: [],
    campusZones: [],
    recoveryStages: [],
    stats: {},
    activeView: "command",
    selectedZone: "all",
    pendingReportType: "lost",
  },

  esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  toast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 250);
    }, 3800);
  },

  setLoading(show, text = "AI Detective Agents analyzing evidence...") {
    const loader = document.getElementById("globalLoader");
    const label = document.getElementById("loaderText");
    if (text) label.textContent = text;
    loader.classList.toggle("hidden", !show);
  },

  async api(url, options = {}) {
    const cfg = { credentials: "same-origin", ...options };
    if (cfg.body && !(cfg.body instanceof FormData) && typeof cfg.body === "object") {
      cfg.headers = { "Content-Type": "application/json", ...(cfg.headers || {}) };
      cfg.body = JSON.stringify(cfg.body);
    }
    const res = await fetch(url, cfg);
    let data = {};
    try {
      data = await res.json();
    } catch {
      data = {};
    }
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  },

  openModal(id) {
    document.getElementById(id).classList.remove("hidden");
  },

  closeModal(id) {
    document.getElementById(id).classList.add("hidden");
  },

  switchView(viewName) {
    if ((viewName === "history") && !this.state.user) {
      this.openAuthModal("login");
      this.toast("Please sign in to access your history & profile.", "error");
      return;
    }
    if (viewName === "admin" && (!this.state.user || this.state.user.role !== "admin")) {
      this.toast("Admin privileges required.", "error");
      return;
    }

    this.state.activeView = viewName;
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    const target = document.getElementById(`view-${viewName}`);
    if (target) target.classList.add("active");

    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === viewName);
    });
    document.getElementById("navLinks").classList.remove("open");

    if (viewName === "command") {
      this.loadRadar();
      this.loadReports();
      this.loadAgentsPanel();
    } else if (viewName === "cases") {
      this.loadCases();
    } else if (viewName === "agents") {
      this.loadAgentsPanel();
    } else if (viewName === "history") {
      this.loadProfileAndHistory();
    } else if (viewName === "admin") {
      this.loadAdminOverview();
    }
  },

  openAuthModal(tab = "login") {
    const isReg = tab === "register";
    document.getElementById("authModalTitle").textContent = isReg ? "Create FINDORA Account" : "Sign In to FINDORA";
    document.getElementById("tabLoginBtn").classList.toggle("active", !isReg);
    document.getElementById("tabRegisterBtn").classList.toggle("active", isReg);
    document.getElementById("loginForm").classList.toggle("hidden", isReg);
    document.getElementById("registerForm").classList.toggle("hidden", !isReg);
    this.openModal("authModal");
  },

  saveDemoAuthToken(email, token) {
    if (!email || !token) return;
    try {
      const key = "findora_demo_tokens";
      const map = JSON.parse(localStorage.getItem(key) || "{}");
      map[email.trim().toLowerCase()] = token;
      localStorage.setItem(key, JSON.stringify(map));
    } catch {
      /* ignore storage errors */
    }
  },

  getDemoAuthToken(email) {
    if (!email) return "";
    try {
      const map = JSON.parse(localStorage.getItem("findora_demo_tokens") || "{}");
      return map[email.trim().toLowerCase()] || "";
    } catch {
      return "";
    }
  },

  syncAuthUI() {
    const u = this.state.user;
    const isAuth = Boolean(u);
    const isAdmin = isAuth && u.role === "admin";

    document.getElementById("authGuestControls")?.classList.toggle("hidden", isAuth);
    document.getElementById("authUserControls")?.classList.toggle("hidden", !isAuth);

    document.querySelectorAll(".guest-only").forEach((el) => el.classList.toggle("hidden", isAuth));
    document.querySelectorAll(".auth-only").forEach((el) => el.classList.toggle("hidden", !isAuth));
    document.querySelectorAll(".admin-only").forEach((el) => el.classList.toggle("hidden", !isAdmin));

    if (isAuth) {
      const initials = (u.full_name || "U")
        .split(/\s+/)
        .map((p) => p[0])
        .join("")
        .slice(0, 2)
        .toUpperCase();
      document.getElementById("userAvatarInitials").textContent = initials;
      document.getElementById("userDisplayName").textContent = u.full_name;
      document.getElementById("userDisplayRole").textContent = u.role.toUpperCase();
      this.loadNotifications();
    } else {
      document.getElementById("notifBadge")?.classList.add("hidden");
      document.getElementById("notifDrawer")?.classList.add("hidden");
    }
  },

  async bootstrap() {
    try {
      const data = await this.api("/api/bootstrap");
      this.state.user = data.user;
      this.state.ephemeralStorage = Boolean(data.ephemeral_storage);
      this.state.categories = data.categories;
      this.state.campusZones = data.campus_zones;
      this.state.recoveryStages = data.recovery_stages;
      this.state.stats = data.stats;

      const notice = document.getElementById("ephemeralAuthNotice");
      if (notice) notice.classList.toggle("hidden", !this.state.ephemeralStorage);

      this.populateDropdowns();
      this.renderStats();
      this.syncAuthUI();
      await Promise.all([this.loadRadar(), this.loadReports(), this.loadAgentsPanel(), this.updateCaseBadge()]);
    } catch (err) {
      this.toast(err.message, "error");
    }
  },

  populateDropdowns() {
    const catSelects = [document.getElementById("filterCategorySelect"), document.getElementById("repCategory")];
    catSelects.forEach((sel, idx) => {
      if (!sel) return;
      sel.innerHTML = idx === 0 ? '<option value="all">All Categories</option>' : "";
      this.state.categories.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c;
        opt.textContent = c;
        sel.appendChild(opt);
      });
    });

    const zoneSelects = [document.getElementById("filterZoneSelect"), document.getElementById("repZone")];
    zoneSelects.forEach((sel, idx) => {
      if (!sel) return;
      sel.innerHTML = idx === 0 ? '<option value="all">All Campus Zones</option>' : "";
      this.state.campusZones.forEach((z) => {
        const opt = document.createElement("option");
        opt.value = z.name;
        opt.textContent = z.name;
        sel.appendChild(opt);
      });
    });
  },

  renderStats() {
    const s = this.state.stats || {};
    document.getElementById("statTotalReports").textContent = s.total_reports ?? 0;
    document.getElementById("statActiveLost").textContent = s.active_lost ?? 0;
    document.getElementById("statActiveFound").textContent = s.active_found ?? 0;
    document.getElementById("statRecovered").textContent = s.recovered_count ?? 0;
    document.getElementById("statCasesSub").textContent = `${s.total_cases ?? 0} Case Files`;
  },

  async updateCaseBadge() {
    try {
      const data = await this.api("/api/cases");
      document.getElementById("navCasesCount").textContent = data.cases.length;
    } catch {
      /* silent */
    }
  },

  async loadNotifications() {
    if (!this.state.user) return;
    try {
      const data = await this.api("/api/notifications");
      const badge = document.getElementById("notifBadge");
      badge.textContent = data.unread_count;
      badge.classList.toggle("hidden", data.unread_count === 0);

      const list = document.getElementById("notifList");
      if (!data.notifications.length) {
        list.innerHTML = '<p class="muted small-text">No notifications yet. AI agents will alert you here.</p>';
        return;
      }
      list.innerHTML = data.notifications
        .map(
          (n) => `
          <div class="notif-item ${n.is_read ? "" : "unread"}" data-notif-id="${n.id}" data-case-code="${this.esc(n.related_case_code)}">
            <div style="display:flex;justify-content:space-between;gap:8px;">
              <strong>${this.esc(n.title)}</strong>
              <small class="muted">${this.esc(n.created_at.slice(5, 16))}</small>
            </div>
            <p class="small-text" style="margin:5px 0 0;color:#cbd5e1;">${this.esc(n.message)}</p>
          </div>
        `
        )
        .join("");

      list.querySelectorAll(".notif-item").forEach((el) => {
        el.addEventListener("click", async () => {
          await this.api(`/api/notifications/${el.dataset.notifId}/read`, { method: "POST" });
          await this.loadNotifications();
          if (el.dataset.caseCode) {
            document.getElementById("notifDrawer").classList.add("hidden");
            this.switchView("cases");
          }
        });
      });
    } catch {
      /* silent */
    }
  },
};

document.addEventListener("DOMContentLoaded", () => {
  const F = window.FINDORA;

  // Navigation buttons
  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      F.switchView(btn.dataset.view);
    });
  });

  document.querySelectorAll("[data-view-jump]").forEach((btn) => {
    btn.addEventListener("click", () => F.switchView(btn.dataset.viewJump));
  });

  document.getElementById("mobileMenuBtn").addEventListener("click", () => {
    document.getElementById("navLinks").classList.toggle("open");
  });

  // Modal closers
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => F.closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", (e) => {
      if (e.target === bd) bd.classList.add("hidden");
    });
  });

  // Auth modals
  document.getElementById("openLoginBtn")?.addEventListener("click", () => F.openAuthModal("login"));
  document.getElementById("openRegisterBtn")?.addEventListener("click", () => F.openAuthModal("register"));
  document.getElementById("heroQuickSignInBtn")?.addEventListener("click", () => F.openAuthModal("login"));
  document.getElementById("tabLoginBtn").addEventListener("click", () => F.openAuthModal("login"));
  document.getElementById("tabRegisterBtn").addEventListener("click", () => F.openAuthModal("register"));

  // Simple Quick Sign In for everyone
  document.getElementById("quickAccessBtn")?.addEventListener("click", async () => {
    try {
      F.setLoading(true, "Signing you in...");
      const fullName = document.getElementById("quickAccessName")?.value.trim() || "";
      const res = await F.api("/api/auth/quick-access", {
        method: "POST",
        body: { full_name: fullName },
      });
      if (res.demo_auth_token && res.user) {
        F.saveDemoAuthToken(res.user.email, res.demo_auth_token);
      }
      F.closeModal("authModal");
      F.toast(res.message, "success");
      await F.bootstrap();
    } catch (err) {
      F.toast(err.message, "error");
    } finally {
      F.setLoading(false);
    }
  });

  // Login submit
  document.getElementById("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      F.setLoading(true, "Verifying credentials...");
      const email = document.getElementById("loginEmail").value.trim().toLowerCase();
      const password = document.getElementById("loginPassword").value;
      const res = await F.api("/api/auth/login", {
        method: "POST",
        body: {
          email,
          password,
          demo_auth_token: F.getDemoAuthToken(email),
        },
      });
      if (res.demo_auth_token && res.user) {
        F.saveDemoAuthToken(res.user.email, res.demo_auth_token);
      }
      F.closeModal("authModal");
      F.toast(res.message, "success");
      await F.bootstrap();
    } catch (err) {
      F.toast(err.message, "error");
    } finally {
      F.setLoading(false);
    }
  });

  // Register submit
  document.getElementById("registerForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      F.setLoading(true, "Creating FINDORA account...");
      const email = document.getElementById("regEmail").value.trim().toLowerCase();
      const res = await F.api("/api/auth/register", {
        method: "POST",
        body: {
          full_name: document.getElementById("regFullName").value.trim(),
          email,
          password: document.getElementById("regPassword").value,
        },
      });
      if (res.demo_auth_token && res.user) {
        F.saveDemoAuthToken(res.user.email, res.demo_auth_token);
      }
      F.closeModal("authModal");
      F.toast(res.message, "success");
      await F.bootstrap();
    } catch (err) {
      F.toast(err.message, "error");
    } finally {
      F.setLoading(false);
    }
  });

  // Demo Mode quick login buttons
  document.querySelectorAll(".demo-switch").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        F.setLoading(true, "Activating Demo Mode preset...");
        const res = await F.api("/api/auth/demo-login", {
          method: "POST",
          body: { preset: btn.dataset.preset },
        });
        F.closeModal("authModal");
        F.toast(res.message, "success");
        await F.bootstrap();
        if (btn.dataset.preset === "admin") {
          F.switchView("admin");
        } else if (F.state.activeView === "admin") {
          F.switchView("command");
        }
      } catch (err) {
        F.toast(err.message, "error");
      } finally {
        F.setLoading(false);
      }
    });
  });

  // Logout
  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await F.api("/api/auth/logout", { method: "POST" });
    F.toast("Signed out.", "info");
    if (F.state.activeView === "admin" || F.state.activeView === "history") {
      F.state.activeView = "command";
    }
    await F.bootstrap();
    F.switchView("command");
  });

  // Notification Drawer
  document.getElementById("notifTriggerBtn").addEventListener("click", async () => {
    const drawer = document.getElementById("notifDrawer");
    drawer.classList.toggle("hidden");
    if (!drawer.classList.contains("hidden")) {
      await F.loadNotifications();
    }
  });
  document.getElementById("closeNotifDrawerBtn").addEventListener("click", () => {
    document.getElementById("notifDrawer").classList.add("hidden");
  });
  document.getElementById("markAllNotifsBtn").addEventListener("click", async () => {
    await F.api("/api/notifications/read-all", { method: "POST" });
    await F.loadNotifications();
    F.toast("All notifications marked as read.", "success");
  });

  F.bootstrap();
});
