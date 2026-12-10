(function () {
  const F = window.FINDORA;
  let adminData = null;
  let activeAdminTab = "verifications";

  function renderAdminStats(s) {
    const grid = document.getElementById("adminStatsGrid");
    const cards = [
      ["Registered Users", s.total_users, "text-cyan"],
      ["Total Reports", `${s.total_reports} (${s.lost_reports}L / ${s.found_reports}F)`, ""],
      ["AI Matches / Cases", s.total_matches, "text-purple"],
      ["Pending Verifications", s.pending_verifications, "text-cyan"],
      ["Recovered Items", s.recovered_cases, "text-emerald"],
      ["Suspicious Flagged", s.suspicious_reports, "text-rose"],
    ];
    grid.innerHTML = cards
      .map(
        ([label, val, cls]) => `
        <div class="stat-card glass-sub">
          <span class="stat-label">${label}</span>
          <strong class="stat-value ${cls}" style="font-size:1.55rem;">${val}</strong>
        </div>
      `
      )
      .join("");
  }

  function renderTab() {
    if (!adminData) return;
    const container = document.getElementById("adminTabContent");

    if (activeAdminTab === "verifications") {
      const rows = adminData.verifications || [];
      if (!rows.length) {
        container.innerHTML = '<p class="muted">No verification requests yet.</p>';
        return;
      }
      container.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Case</th><th>Claimant</th><th>AI Alignment</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${rows
                .map(
                  (v) => `
                <tr>
                  <td><code>${F.esc(v.case_code)}</code></td>
                  <td>${F.esc(v.claimant_name)} <small class="muted">(${F.esc(v.claimant_student_id)})</small></td>
                  <td><strong>${v.ai_eval_score}%</strong><br/><small class="muted">${F.esc(v.ai_eval_notes)}</small></td>
                  <td><span class="badge ${v.status === "approved" ? "badge-recovered" : v.status === "rejected" ? "badge-flag" : "badge-verifying"}">${F.esc(v.status)}</span></td>
                  <td><button class="btn btn-xs btn-cyan admin-open-case-btn" data-match-id="${v.match_id}">Review Case</button></td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
      container.querySelectorAll(".admin-open-case-btn").forEach((b) => {
        b.addEventListener("click", () => F.openCaseModal(b.dataset.matchId));
      });
    } else if (activeAdminTab === "suspicious") {
      const rows = adminData.suspicious_reports || [];
      if (!rows.length) {
        container.innerHTML = '<p class="text-emerald">No suspicious or flagged reports detected.</p>';
        return;
      }
      container.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Report</th><th>Reporter</th><th>Score</th><th>Reason</th><th>Actions</th></tr></thead>
            <tbody>
              ${rows
                .map(
                  (r) => `
                <tr>
                  <td><code>${F.esc(r.report_code)}</code><br/><strong>${F.esc(r.item_name)}</strong></td>
                  <td>${F.esc(r.reporter_name)}</td>
                  <td class="text-rose"><strong>${r.suspicion_score}/100</strong></td>
                  <td class="small-text muted">${F.esc(r.suspicion_reason || "Elevated score")}</td>
                  <td style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button class="btn btn-xs btn-outline clear-flag-btn" data-id="${r.id}">Clear Flag</button>
                    <button class="btn btn-xs btn-danger admin-del-rep-btn" data-id="${r.id}">Remove</button>
                  </td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
      container.querySelectorAll(".clear-flag-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          const res = await F.api(`/api/admin/reports/${b.dataset.id}/clear-flag`, { method: "POST" });
          F.toast(res.message, "success");
          F.loadAdminOverview();
        });
      });
      container.querySelectorAll(".admin-del-rep-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          if (!confirm("Permanently remove this flagged report?")) return;
          const res = await F.api(`/api/reports/${b.dataset.id}`, { method: "DELETE" });
          F.toast(res.message, "success");
          F.loadAdminOverview();
          F.bootstrap();
        });
      });
    } else if (activeAdminTab === "users") {
      const rows = adminData.users || [];
      container.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Student ID</th><th>Name</th><th>Email</th><th>Role</th><th>Reports</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${rows
                .map(
                  (u) => `
                <tr>
                  <td><code>${F.esc(u.student_id)}</code></td>
                  <td>${F.esc(u.full_name)} ${u.is_demo ? '<span class="demo-pill">DEMO</span>' : ""}</td>
                  <td class="small-text muted">${F.esc(u.email)}</td>
                  <td>${F.esc(u.role)}</td>
                  <td>${u.report_count}</td>
                  <td><span class="badge ${u.is_active ? "badge-recovered" : "badge-flag"}">${u.is_active ? "Active" : "Suspended"}</span></td>
                  <td>
                    ${
                      u.id === F.state.user?.id
                        ? '<small class="muted">You</small>'
                        : `<button class="btn btn-xs btn-ghost toggle-user-btn" data-id="${u.id}">${u.is_active ? "Suspend" : "Activate"}</button>`
                    }
                  </td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
      container.querySelectorAll(".toggle-user-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            const res = await F.api(`/api/admin/users/${b.dataset.id}/toggle`, { method: "POST" });
            F.toast(res.message, "success");
            F.loadAdminOverview();
          } catch (err) {
            F.toast(err.message, "error");
          }
        });
      });
    } else if (activeAdminTab === "reports") {
      F.api("/api/reports").then((res) => {
        const reps = res.reports || [];
        container.innerHTML = `
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Code</th><th>Type</th><th>Item</th><th>Zone</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                ${reps
                  .map(
                    (r) => `
                  <tr>
                    <td><code>${F.esc(r.report_code)}</code></td>
                    <td><span class="badge ${r.report_type === "lost" ? "badge-lost" : "badge-found"}">${F.esc(r.report_type)}</span></td>
                    <td>${F.esc(r.item_name)}</td>
                    <td class="small-text muted">${F.esc(r.location_zone)}</td>
                    <td>${F.esc(r.status)}</td>
                    <td style="display:flex;gap:6px;">
                      <button class="btn btn-xs btn-outline adm-inspect-rep" data-id="${r.id}">Inspect</button>
                      <button class="btn btn-xs btn-danger adm-rm-rep" data-id="${r.id}">Delete</button>
                    </td>
                  </tr>
                `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        `;
        container.querySelectorAll(".adm-inspect-rep").forEach((b) => {
          b.addEventListener("click", () => F.openReportDetail(b.dataset.id));
        });
        container.querySelectorAll(".adm-rm-rep").forEach((b) => {
          b.addEventListener("click", async () => {
            if (!confirm("Delete this report?")) return;
            await F.api(`/api/reports/${b.dataset.id}`, { method: "DELETE" });
            F.toast("Report deleted.", "success");
            F.loadAdminOverview();
            F.bootstrap();
          });
        });
      });
    } else if (activeAdminTab === "categories") {
      const cats = adminData.categories || [];
      const maxC = Math.max(1, ...cats.map((c) => c.cnt));
      container.innerHTML = `
        <div class="factor-bar-list">
          ${cats
            .map(
              (c) => `
            <div class="factor-row" style="grid-template-columns:190px 1fr 60px;">
              <span>${F.esc(c.category)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.round((c.cnt / maxC) * 100)}%"></div></div>
              <strong>${c.cnt}</strong>
            </div>
          `
            )
            .join("")}
        </div>
      `;
    }
  }

  F.loadAdminOverview = async function () {
    try {
      adminData = await F.api("/api/admin/overview");
      renderAdminStats(adminData.stats);
      renderTab();
    } catch (err) {
      document.getElementById("adminTabContent").innerHTML = `<p class="text-rose">${F.esc(err.message)}</p>`;
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeAdminTab = btn.dataset.adminTab;
        document.querySelectorAll("[data-admin-tab]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        renderTab();
      });
    });

    document.getElementById("adminRescanAllBtn")?.addEventListener("click", async () => {
      try {
        F.setLoading(true, "Running global Visual Detective scan...");
        const res = await F.api("/api/admin/rescan-all", { method: "POST" });
        F.toast(res.message, "success");
        await F.bootstrap();
        await F.loadAdminOverview();
      } catch (err) {
        F.toast(err.message, "error");
      } finally {
        F.setLoading(false);
      }
    });
  });
})();
