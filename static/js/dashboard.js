(function () {
  const F = window.FINDORA;
  let demoGeneratedBlob = null;

  function stageLabel(stage) {
    const map = {
      ai_matched: "AI Matched",
      verification_pending: "Verifying Owner",
      verified: "Owner Verified",
      handover_scheduled: "Handover Scheduled",
      recovered: "Recovered",
      rejected: "Claim Declined",
    };
    return map[stage] || stage;
  }

  function statusBadge(status) {
    const cls = {
      active: "badge-active",
      matched: "badge-matched",
      verifying: "badge-verifying",
      recovered: "badge-recovered",
      closed: "badge-active",
    }[status] || "badge-active";
    return `<span class="badge ${cls}">${F.esc(status)}</span>`;
  }

  // -------------------- CAMPUS LOST ITEM RADAR --------------------
  F.loadRadar = async function () {
    try {
      const data = await F.api("/api/radar");
      const layer = document.getElementById("radarZonesLayer");
      if (!layer) return;

      layer.innerHTML = data.zones
        .map((z) => {
          const isSelected = F.state.selectedZone === z.name;
          const r = 14 + Math.min(18, z.total_active * 4);
          let color = "#22d3ee";
          if (z.lost_count > z.found_count) color = "#a855f7";
          else if (z.active_matches > 0) color = "#10b981";
          const stroke = isSelected ? "#ffffff" : color;

          return `
            <g class="radar-zone-node" data-zone="${F.esc(z.name)}">
              <circle cx="${z.x}" cy="${z.y}" r="${r + 10}" fill="${color}" fill-opacity="${z.total_active ? 0.16 : 0.05}">
                ${z.total_active ? `<animate attributeName="r" values="${r + 6};${r + 16};${r + 6}" dur="2.6s" repeatCount="indefinite" />` : ""}
              </circle>
              <circle class="zone-core" cx="${z.x}" cy="${z.y}" r="${r}" fill="rgba(11,19,43,0.9)" stroke="${stroke}" stroke-width="${isSelected ? 3 : 2}" />
              <text x="${z.x}" y="${z.y + 4}" text-anchor="middle" fill="#f8fafc" font-size="10" font-weight="700" font-family="JetBrains Mono, monospace">${z.total_active}</text>
              <text x="${z.x}" y="${z.y + r + 15}" text-anchor="middle" fill="#cbd5e1" font-size="11" font-weight="600">${F.esc(z.code)}</text>
              <title>${F.esc(z.name)} — Lost: ${z.lost_count}, Found: ${z.found_count}, Matched: ${z.active_matches}</title>
            </g>
          `;
        })
        .join("");

      layer.querySelectorAll(".radar-zone-node").forEach((node) => {
        node.addEventListener("click", () => {
          const zone = node.dataset.zone;
          F.state.selectedZone = F.state.selectedZone === zone ? "all" : zone;
          document.getElementById("filterZoneSelect").value = F.state.selectedZone;
          F.loadRadar();
          F.loadReports();
        });
      });
    } catch {
      /* silent */
    }
  };

  // -------------------- REPORTS FEED --------------------
  F.loadReports = async function () {
    const params = new URLSearchParams();
    const q = document.getElementById("filterSearchInput")?.value.trim() || "";
    const type = document.getElementById("filterTypeSelect")?.value || "";
    const cat = document.getElementById("filterCategorySelect")?.value || "all";
    const zone = document.getElementById("filterZoneSelect")?.value || "all";
    const status = document.getElementById("filterStatusSelect")?.value || "all";

    if (q) params.set("q", q);
    if (type) params.set("type", type);
    if (cat !== "all") params.set("category", cat);
    if (zone !== "all") params.set("zone", zone);
    if (status !== "all") params.set("status", status);

    const grid = document.getElementById("reportsGrid");
    try {
      const data = await F.api(`/api/reports?${params.toString()}`);
      document.getElementById("feedCountLabel").textContent = `${data.reports.length} report(s)`;

      if (!data.reports.length) {
        grid.innerHTML = `<div class="glass-sub" style="padding:28px;grid-column:1/-1;text-align:center;">
          <p class="muted">No items match your current filters. Try clearing filters or submit a new report.</p>
        </div>`;
        return;
      }

      grid.innerHTML = data.reports
        .map((r) => {
          const imgHtml = r.image_url
            ? `<img src="${F.esc(r.image_url)}" alt="${F.esc(r.item_name)}" loading="lazy" />`
            : `<div class="no-img-placeholder">No photo uploaded<br/><small>Text &amp; metadata indexed</small></div>`;
          const typeBadge = `<span class="badge ${r.report_type === "lost" ? "badge-lost" : "badge-found"}">${F.esc(r.report_type)}</span>`;
          const flagBadge = r.suspicious_flag ? `<span class="badge badge-flag">Flagged</span>` : "";
          const demoBadge = r.is_demo ? `<span class="badge badge-demo">Demo</span>` : "";

          return `
            <article class="report-card glass-sub" data-report-id="${r.id}">
              <div class="report-thumb">
                ${imgHtml}
                <div class="badge-row">
                  <div style="display:flex;gap:5px;">${typeBadge}${flagBadge}</div>
                  <div style="display:flex;gap:5px;">${demoBadge}${statusBadge(r.status)}</div>
                </div>
              </div>
              <div class="report-body">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                  <span class="small-text text-cyan" style="font-family:'JetBrains Mono',monospace;">${F.esc(r.report_code)}</span>
                  <span class="small-text muted">${F.esc(r.category)}</span>
                </div>
                <h3 class="report-title">${F.esc(r.item_name)}</h3>
                <p class="report-desc">${F.esc(r.description)}</p>
                <div class="report-meta">
                  <span>📍 ${F.esc(r.location_zone)}</span>
                  <span>📅 ${F.esc(r.event_date)}</span>
                </div>
                <div class="report-footer">
                  <span class="muted">By ${F.esc(r.reporter_name)}</span>
                  ${
                    r.match_count > 0
                      ? `<span class="text-emerald" style="font-weight:700;">${r.match_count} Match (${r.top_confidence}%)</span>`
                      : `<span class="muted">Scanning...</span>`
                  }
                </div>
              </div>
            </article>
          `;
        })
        .join("");

      grid.querySelectorAll(".report-card").forEach((card) => {
        card.addEventListener("click", () => F.openReportDetail(card.dataset.reportId));
      });
    } catch (err) {
      grid.innerHTML = `<p class="text-rose">${F.esc(err.message)}</p>`;
    }
  };

  F.openReportDetail = async function (reportId) {
    try {
      F.setLoading(true, "Loading Report Dossier...");
      const data = await F.api(`/api/reports/${reportId}`);
      const r = data.report;
      const body = document.getElementById("reportDetailBody");
      document.getElementById("reportDetailTitle").textContent = `${r.report_code} — ${r.item_name}`;

      body.innerHTML = `
        <div class="compare-grid">
          <div class="glass-sub compare-box">
            ${r.image_url ? `<img src="${F.esc(r.image_url)}" alt="${F.esc(r.item_name)}" />` : `<div class="no-img-placeholder" style="padding:45px 10px;">No image uploaded</div>`}
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
              <span class="badge ${r.report_type === "lost" ? "badge-lost" : "badge-found"}">${F.esc(r.report_type)}</span>
              ${statusBadge(r.status)}
              ${r.dominant_color ? `<span class="badge badge-active">Dominant: ${F.esc(r.dominant_color)}</span>` : ""}
            </div>
          </div>
          <div class="glass-sub compare-box" style="display:flex;flex-direction:column;gap:8px;">
            <div><strong>Category:</strong> ${F.esc(r.category)}</div>
            <div><strong>Brand / Color:</strong> ${F.esc(r.brand_color || "Not specified")}</div>
            <div><strong>Campus Zone:</strong> ${F.esc(r.location_zone)} ${r.location_detail ? `(${F.esc(r.location_detail)})` : ""}</div>
            <div><strong>Event Date:</strong> ${F.esc(r.event_date)}</div>
            <div><strong>Description:</strong><br/><span class="muted">${F.esc(r.description)}</span></div>
            <div><strong>Unique Characteristics:</strong><br/><span class="text-cyan">${F.esc(r.unique_features || "None listed")}</span></div>
            ${r.private_secret ? `<div><strong>Your Private Secret:</strong> <span class="text-purple">${F.esc(r.private_secret)}</span></div>` : ""}
            ${r.suspicion_reason ? `<div class="text-rose small-text"><strong>Suspicion Alert (${r.suspicion_score}/100):</strong> ${F.esc(r.suspicion_reason)}</div>` : ""}
          </div>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;">
          ${r.match_count || r.status === "matched" || r.status === "verifying" ? `<button class="btn btn-cyan btn-sm" id="jumpToCasesFromReport">View AI Matches in Case Files</button>` : ""}
          ${(r.is_owner || (F.state.user && F.state.user.role === "admin")) ? `<button class="btn btn-primary btn-sm" id="rescanReportBtn">Re-Scan with Visual Detective</button>` : ""}
          ${(r.is_owner || (F.state.user && F.state.user.role === "admin")) ? `<button class="btn btn-danger btn-sm" id="deleteReportBtn">Delete Report</button>` : ""}
        </div>
        <h4 style="margin:6px 0 8px;">Agent Investigation Log</h4>
        <div class="agent-logs-feed" style="max-height:180px;">
          ${
            data.agent_logs.length
              ? data.agent_logs
                  .map(
                    (l) => `<div class="log-row"><div><strong>${F.esc(l.agent_name)}:</strong> ${F.esc(l.summary)}</div><small class="muted">${F.esc(l.created_at.slice(11, 19))}</small></div>`
                  )
                  .join("")
              : '<p class="muted small-text">No logs recorded.</p>'
          }
        </div>
      `;

      document.getElementById("jumpToCasesFromReport")?.addEventListener("click", () => {
        F.closeModal("reportDetailModal");
        F.switchView("cases");
      });

      document.getElementById("rescanReportBtn")?.addEventListener("click", async () => {
        try {
          F.setLoading(true, "Agent 2 Visual Detective scanning...");
          const res = await F.api(`/api/reports/${r.id}/rescan`, { method: "POST" });
          F.toast(res.message, "success");
          F.closeModal("reportDetailModal");
          await F.bootstrap();
        } catch (err) {
          F.toast(err.message, "error");
        } finally {
          F.setLoading(false);
        }
      });

      document.getElementById("deleteReportBtn")?.addEventListener("click", async () => {
        if (!confirm(`Delete report ${r.report_code}?`)) return;
        try {
          const res = await F.api(`/api/reports/${r.id}`, { method: "DELETE" });
          F.toast(res.message, "success");
          F.closeModal("reportDetailModal");
          await F.bootstrap();
          if (F.state.activeView === "history") F.loadProfileAndHistory();
        } catch (err) {
          F.toast(err.message, "error");
        }
      });

      F.openModal("reportDetailModal");
    } catch (err) {
      F.toast(err.message, "error");
    } finally {
      F.setLoading(false);
    }
  };

  // -------------------- REPORT SUBMISSION + DEMO BLUE BACKPACK --------------------
  F.openReportModal = function (type = "lost") {
    if (!F.state.user) {
      F.openAuthModal("login");
      F.toast("Please sign in (or use Demo Mode) to submit a report.", "error");
      return;
    }
    const form = document.getElementById("reportForm");
    form.reset();
    demoGeneratedBlob = null;
    document.getElementById("uploadPreviewWrap").classList.add("hidden");
    document.getElementById("uploadPlaceholder").classList.remove("hidden");

    const radio = form.querySelector(`input[name="report_type"][value="${type}"]`);
    if (radio) radio.checked = true;
    document.getElementById("repDate").value = new Date().toISOString().slice(0, 10);
    document.getElementById("reportModalTitle").textContent = type === "lost" ? "Report Lost Item" : "Report Found Item";
    F.openModal("reportModal");
  };

  function generateBackpackCanvasBlob(variant) {
    return new Promise((resolve) => {
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = 240;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = variant === "lost" ? "#0b132b" : "#101b38";
      ctx.fillRect(0, 0, 320, 240);

      // Backpack main body (navy/royal blue)
      ctx.fillStyle = variant === "lost" ? "#1d4ed8" : "#1e40af";
      ctx.beginPath();
      ctx.roundRect(96, 46, 128, 152, 26);
      ctx.fill();

      // Top handle
      ctx.strokeStyle = "#60a5fa";
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(160, 46, 18, Math.PI, 0);
      ctx.stroke();

      // Front zipper pocket
      ctx.fillStyle = "#172554";
      ctx.beginPath();
      ctx.roundRect(112, 118, 96, 62, 14);
      ctx.fill();

      // Cyan reflective stripe
      ctx.fillStyle = "#22d3ee";
      ctx.fillRect(116, 106, 88, 5);

      // Silver star/rocket charm
      ctx.fillStyle = "#e2e8f0";
      ctx.beginPath();
      ctx.arc(204, 130, 8, 0, Math.PI * 2);
      ctx.fill();

      canvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.88);
    });
  }

  async function prefillBackpack(type) {
    const form = document.getElementById("reportForm");
    form.querySelector(`input[name="report_type"][value="${type}"]`).checked = true;
    document.getElementById("reportModalTitle").textContent = type === "lost" ? "Report Lost Item (Demo Autofill)" : "Report Found Item (Demo Autofill)";
    document.getElementById("repDate").value = new Date().toISOString().slice(0, 10);
    document.getElementById("repCategory").value = "Bags & Backpacks";

    if (type === "lost") {
      document.getElementById("repItemName").value = "Navy Blue Nike Laptop Backpack";
      document.getElementById("repBrandColor").value = "Navy Blue / Nike";
      document.getElementById("repZone").value = "Central Library";
      document.getElementById("repLocDetail").value = "3rd Floor Reading Carrel near window";
      document.getElementById("repDescription").value = "Blue Nike campus backpack with cyan reflective stripe across the front pocket. Left beside the study desk after evening group prep.";
      document.getElementById("repUniqueFeatures").value = "Silver rocket keychain on front zipper, cyan reflective stripe";
      document.getElementById("repPrivateSecret").value = "Contains a green Python notebook and red USB drive inside inner mesh pocket";
    } else {
      document.getElementById("repItemName").value = "Blue Backpack with Reflective Stripe";
      document.getElementById("repBrandColor").value = "Navy Blue / Nike";
      document.getElementById("repZone").value = "Main Quad";
      document.getElementById("repLocDetail").value = "Turned in at Student Help Desk outside Library path";
      document.getElementById("repDescription").value = "Found a navy blue backpack with a bright cyan stripe and a metallic silver keychain attached to the front pocket zipper.";
      document.getElementById("repUniqueFeatures").value = "Silver rocket keychain on zipper, cyan stripe";
      document.getElementById("repPrivateSecret").value = "Green Python notebook and red USB flash drive spotted inside inner pocket";
    }

    demoGeneratedBlob = await generateBackpackCanvasBlob(type);
    const previewUrl = URL.createObjectURL(demoGeneratedBlob);
    document.getElementById("uploadPreviewImg").src = previewUrl;
    document.getElementById("uploadFileName").textContent = `demo_${type}_blue_backpack.jpg (Demo Mode Sample Image)`;
    document.getElementById("uploadPreviewWrap").classList.remove("hidden");
    document.getElementById("uploadPlaceholder").classList.add("hidden");
    F.toast(`Demo Mode: Prefilled ${type} Blue Backpack report with sample image.`, "info");
  }

  // -------------------- CASE FILES & VERIFICATION / RECOVERY --------------------
  F.loadCases = async function () {
    const list = document.getElementById("casesList");
    const stage = document.getElementById("caseStageFilter")?.value || "all";
    const mine = document.getElementById("caseMineOnly")?.checked ? "1" : "0";
    const params = new URLSearchParams();
    if (stage !== "all") params.set("stage", stage);
    if (mine === "1" && F.state.user) params.set("mine", "1");

    try {
      const data = await F.api(`/api/cases?${params.toString()}`);
      document.getElementById("navCasesCount").textContent = data.cases.length;
      if (!data.cases.length) {
        list.innerHTML = `<div class="glass-sub" style="padding:26px;text-align:center;"><p class="muted">No Digital Detective Case Files match this filter yet.</p></div>`;
        return;
      }

      list.innerHTML = data.cases
        .map((c) => {
          const lImg = c.lost_report.image_url ? `<img class="case-thumb" src="${F.esc(c.lost_report.image_url)}" alt="Lost item" />` : "";
          const fImg = c.found_report.image_url ? `<img class="case-thumb" src="${F.esc(c.found_report.image_url)}" alt="Found item" />` : "";
          return `
            <div class="case-card glass-sub">
              <div>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                  <span class="case-badge">${F.esc(c.case_code)}</span>
                  <span class="badge ${c.recovery_stage === "recovered" ? "badge-recovered" : c.recovery_stage === "rejected" ? "badge-flag" : "badge-matched"}">${F.esc(stageLabel(c.recovery_stage))}</span>
                </div>
                <div class="case-pair">
                  ${lImg}
                  <div>
                    <strong class="text-purple">LOST:</strong> ${F.esc(c.lost_report.item_name)}
                    <div class="small-text muted">${F.esc(c.lost_report.location_zone)} • ${F.esc(c.lost_report.event_date)}</div>
                  </div>
                  <span style="font-size:1.2rem;color:var(--cyan-bright);">⇄</span>
                  ${fImg}
                  <div>
                    <strong class="text-cyan">FOUND:</strong> ${F.esc(c.found_report.item_name)}
                    <div class="small-text muted">${F.esc(c.found_report.location_zone)} • ${F.esc(c.found_report.event_date)}</div>
                  </div>
                </div>
                <p class="small-text muted" style="margin:6px 0 0;">
                  ${F.esc((c.explanation.reasons || [])[0] || "")} ${F.esc((c.explanation.reasons || [])[1] || "")}
                </p>
              </div>
              <div style="display:flex;flex-direction:column;align-items:center;gap:10px;">
                <div class="score-ring" style="--pct:${c.confidence_score};">
                  <span>${c.confidence_score}%</span>
                </div>
                <button class="btn btn-cyan btn-sm open-case-btn" data-case-id="${c.id}">Inspect Case File</button>
              </div>
            </div>
          `;
        })
        .join("");

      list.querySelectorAll(".open-case-btn").forEach((btn) => {
        btn.addEventListener("click", () => F.openCaseModal(btn.dataset.caseId));
      });
    } catch (err) {
      list.innerHTML = `<p class="text-rose">${F.esc(err.message)}</p>`;
    }
  };

  F.openCaseModal = async function (matchId) {
    try {
      F.setLoading(true, "Opening Digital Detective Case File...");
      const data = await F.api(`/api/cases/${matchId}`);
      const c = data.case;
      document.getElementById("caseModalCode").textContent = c.case_code;
      document.getElementById("caseModalTitle").textContent = `${c.lost_report.item_name} ↔ ${c.found_report.item_name}`;

      const stages = ["ai_matched", "verification_pending", "verified", "handover_scheduled", "recovered"];
      const currentIdx = stages.indexOf(c.recovery_stage);
      const stepperHtml = stages
        .map((st, idx) => {
          const cls = c.recovery_stage === "recovered" || idx < currentIdx ? "done" : idx === currentIdx ? "current" : "";
          return `<div class="step-node ${cls}">${idx + 1}. ${F.esc(stageLabel(st))}</div>`;
        })
        .join("");

      const exp = c.explanation || {};
      const scores = c.scores || {};
      const factorRows = [
        ["Visual Similarity", scores.visual],
        ["Text & Semantics", scores.text],
        ["Unique Traits", scores.unique_features],
        ["Category Match", scores.category],
        ["Campus Proximity", scores.location],
        ["Date Timeline", scores.date],
      ]
        .map(
          ([label, val]) => `
          <div class="factor-row">
            <span>${label}</span>
            <div class="bar-track"><div class="bar-fill" style="width:${val}%"></div></div>
            <strong style="text-align:right;">${val}%</strong>
          </div>
        `
        )
        .join("");

      const contactHtml =
        c.lost_report.reporter_email || c.found_report.reporter_email
          ? `<div class="glass-sub" style="padding:12px;margin-top:10px;border-color:rgba(16,185,129,0.5);">
              <strong class="text-emerald">Protected Contact Details Unlocked (Verified):</strong>
              <div class="small-text" style="margin-top:6px;">
                <div><strong>Lost Reporter:</strong> ${F.esc(c.lost_report.reporter_name)} — ${F.esc(c.lost_report.reporter_email || "N/A")} ${c.lost_report.reporter_phone ? `(${F.esc(c.lost_report.reporter_phone)})` : ""}</div>
                <div><strong>Found Reporter:</strong> ${F.esc(c.found_report.reporter_name)} — ${F.esc(c.found_report.reporter_email || "N/A")} ${c.found_report.reporter_phone ? `(${F.esc(c.found_report.reporter_phone)})` : ""}</div>
              </div>
            </div>`
          : `<p class="small-text muted" style="margin-top:10px;">🔒 Reporter emails &amp; phone numbers stay hidden until Ownership Verification is approved.</p>`;

      let actionPanelHtml = "";
      if (!F.state.user) {
        actionPanelHtml = `<div class="glass-sub" style="padding:14px;"><p class="muted small-text" style="margin:0;">Sign in to initiate Ownership Verification or coordinate item recovery.</p></div>`;
      } else if (c.can_claim) {
        actionPanelHtml = `
          <div class="glass-sub" style="padding:16px;">
            <h4 style="margin:0 0 6px;">Agent 3 — Ownership Verification Required</h4>
            <p class="small-text muted" style="margin:0 0 12px;">AI only suggests possible matches. Answer 3 private verification questions to prove rightful ownership.</p>
            <button class="btn btn-primary" id="startVerifBtn">Start Ownership Verification Challenge</button>
            <div id="verifChallengeArea" class="hidden" style="margin-top:14px;"></div>
          </div>
        `;
      } else if (c.verification && c.verification.status === "awaiting_answers" && c.verification.claimant_user_id === F.state.user.id) {
        actionPanelHtml = `
          <div class="glass-sub" style="padding:16px;">
            <h4 style="margin:0 0 8px;">Complete Your Ownership Verification</h4>
            <div id="verifChallengeArea"></div>
          </div>
        `;
      } else if (c.verification && c.verification.status === "pending_review") {
        const v = c.verification;
        actionPanelHtml = `
          <div class="glass-sub" style="padding:16px;border-color:rgba(245,158,11,0.45);">
            <h4 style="margin:0 0 8px;">Verification Pending Review — Claimant: ${F.esc(v.claimant_name)} (${F.esc(v.claimant_student_id)})</h4>
            ${v.ai_eval_score !== null ? `<p class="small-text"><strong>Agent 3 AI Alignment Score:</strong> <span class="text-cyan">${v.ai_eval_score}%</span> — ${F.esc(v.ai_eval_notes)}</p>` : ""}
            ${
              v.answers && v.answers.length
                ? `<div class="stack-form" style="margin:10px 0;">
                    ${v.questions
                      .map(
                        (q, i) => `<div style="background:rgba(5,9,20,0.6);padding:9px;border-radius:8px;">
                          <div class="small-text muted">${F.esc(q.question)}</div>
                          <div class="small-text" style="margin-top:4px;"><strong>Answer:</strong> ${F.esc(v.answers[i] || "")}</div>
                        </div>`
                      )
                      .join("")}
                   </div>`
                : ""
            }
            ${
              c.can_review_verification
                ? `<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px;">
                    <input type="text" id="verifReviewNotes" placeholder="Optional reviewer note..." style="flex:1;min-width:180px;" />
                    <button class="btn btn-emerald btn-sm" id="approveVerifBtn">Approve Ownership</button>
                    <button class="btn btn-danger btn-sm" id="rejectVerifBtn">Reject Claim</button>
                   </div>`
                : `<p class="small-text muted">Waiting for the Finder or Campus Admin to review &amp; approve this claim.</p>`
            }
          </div>
        `;
      } else if (c.can_coordinate_handover) {
        actionPanelHtml = `
          <div class="glass-sub" style="padding:16px;border-color:rgba(16,185,129,0.5);">
            <h4 style="margin:0 0 8px;">Agent 4 — Recovery &amp; Handover Coordination</h4>
            ${
              c.handover_location
                ? `<p class="small-text text-cyan"><strong>Scheduled Handover:</strong> ${F.esc(c.handover_location)} at ${F.esc(c.handover_time)} ${c.handover_notes ? `(${F.esc(c.handover_notes)})` : ""}</p>`
                : `<p class="small-text muted">Ownership verified! Schedule a safe campus handover spot (e.g. Campus Security Desk) or mark as recovered once returned.</p>`
            }
            <form id="handoverForm" class="form-row" style="margin-top:10px;">
              <input type="text" id="handoverLoc" placeholder="Handover spot (e.g. Student Center Desk)" value="${F.esc(c.handover_location)}" required />
              <input type="text" id="handoverTime" placeholder="Date &amp; time (e.g. Today 4:30 PM)" value="${F.esc(c.handover_time)}" required />
              <input type="text" id="handoverNotes" placeholder="Optional notes" value="${F.esc(c.handover_notes)}" />
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="submit" class="btn btn-cyan btn-sm">Schedule Handover</button>
                <button type="button" class="btn btn-emerald btn-sm" id="markRecoveredBtn">Mark Item Recovered</button>
              </div>
            </form>
          </div>
        `;
      } else if (c.recovery_stage === "recovered") {
        actionPanelHtml = `<div class="glass-sub" style="padding:16px;border-color:rgba(52,211,153,0.6);"><strong class="text-emerald">Case Closed — Item Successfully Returned Home!</strong></div>`;
      }

      document.getElementById("caseModalBody").innerHTML = `
        <div class="recovery-stepper">${stepperHtml}</div>
        <div class="compare-grid">
          <div class="glass-sub compare-box">
            <span class="badge badge-lost" style="margin-bottom:8px;display:inline-block;">Lost (${F.esc(c.lost_report.report_code)})</span>
            ${c.lost_report.image_url ? `<img src="${F.esc(c.lost_report.image_url)}" alt="Lost item" />` : `<div class="no-img-placeholder">No photo</div>`}
            <h4>${F.esc(c.lost_report.item_name)}</h4>
            <p class="small-text muted">${F.esc(c.lost_report.description)}</p>
            <div class="small-text">📍 ${F.esc(c.lost_report.location_zone)} • 📅 ${F.esc(c.lost_report.event_date)}</div>
            <div class="small-text text-cyan">Traits: ${F.esc(c.lost_report.unique_features || "None")}</div>
          </div>
          <div class="glass-sub compare-box">
            <span class="badge badge-found" style="margin-bottom:8px;display:inline-block;">Found (${F.esc(c.found_report.report_code)})</span>
            ${c.found_report.image_url ? `<img src="${F.esc(c.found_report.image_url)}" alt="Found item" />` : `<div class="no-img-placeholder">No photo</div>`}
            <h4>${F.esc(c.found_report.item_name)}</h4>
            <p class="small-text muted">${F.esc(c.found_report.description)}</p>
            <div class="small-text">📍 ${F.esc(c.found_report.location_zone)} • 📅 ${F.esc(c.found_report.event_date)}</div>
            <div class="small-text text-cyan">Traits: ${F.esc(c.found_report.unique_features || "None")}</div>
          </div>
        </div>

        <div class="glass-sub" style="padding:16px;margin-bottom:16px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
            <h4 style="margin:0;">Explainable AI Match Breakdown</h4>
            <strong class="text-cyan" style="font-size:1.15rem;">Overall Confidence: ${c.confidence_score}%</strong>
          </div>
          <div class="factor-bar-list">${factorRows}</div>
          <ul class="small-text muted" style="margin:10px 0 0;padding-left:18px;">
            ${(exp.reasons || []).map((r) => `<li>${F.esc(r)}</li>`).join("")}
          </ul>
          ${contactHtml}
        </div>

        ${actionPanelHtml}
      `;

      // Bind dynamic case actions
      const renderChallengeForm = (questions) => {
        const area = document.getElementById("verifChallengeArea");
        area.classList.remove("hidden");
        area.innerHTML = `
          <form id="verifSubmitForm" class="stack-form">
            ${questions
              .map(
                (q, idx) => `
                <div class="field">
                  <label>Q${idx + 1}: ${F.esc(q.question)}</label>
                  <input type="text" class="verif-ans-input" required placeholder="Enter exact private detail..." />
                </div>
              `
              )
              .join("")}
            <button type="submit" class="btn btn-cyan">Submit Answers to Agent 3</button>
          </form>
        `;
        document.getElementById("verifSubmitForm").addEventListener("submit", async (e) => {
          e.preventDefault();
          const answers = Array.from(area.querySelectorAll(".verif-ans-input")).map((i) => i.value);
          try {
            F.setLoading(true, "Agent 3 evaluating ownership clues...");
            const res = await F.api(`/api/cases/${matchId}/verification/submit`, {
              method: "POST",
              body: { answers },
            });
            F.toast(res.message, "success");
            await F.openCaseModal(matchId);
            F.loadCases();
          } catch (err) {
            F.toast(err.message, "error");
          } finally {
            F.setLoading(false);
          }
        });
      };

      if (c.verification && c.verification.status === "awaiting_answers" && c.verification.claimant_user_id === F.state.user?.id) {
        renderChallengeForm(c.verification.questions);
      }

      document.getElementById("startVerifBtn")?.addEventListener("click", async () => {
        try {
          F.setLoading(true, "Agent 3 generating private verification challenge...");
          const res = await F.api(`/api/cases/${matchId}/verification/start`, { method: "POST" });
          renderChallengeForm(res.questions);
        } catch (err) {
          F.toast(err.message, "error");
        } finally {
          F.setLoading(false);
        }
      });

      const handleDecision = async (decision) => {
        try {
          F.setLoading(true, "Updating verification decision...");
          const notes = document.getElementById("verifReviewNotes")?.value || "";
          const res = await F.api(`/api/cases/${matchId}/verification/decide`, {
            method: "POST",
            body: { decision, notes },
          });
          F.toast(res.message, "success");
          await F.openCaseModal(matchId);
          F.loadCases();
          F.loadNotifications();
        } catch (err) {
          F.toast(err.message, "error");
        } finally {
          F.setLoading(false);
        }
      };
      document.getElementById("approveVerifBtn")?.addEventListener("click", () => handleDecision("approve"));
      document.getElementById("rejectVerifBtn")?.addEventListener("click", () => handleDecision("reject"));

      document.getElementById("handoverForm")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          F.setLoading(true, "Agent 4 scheduling handover...");
          const res = await F.api(`/api/cases/${matchId}/handover`, {
            method: "POST",
            body: {
              handover_location: document.getElementById("handoverLoc").value,
              handover_time: document.getElementById("handoverTime").value,
              handover_notes: document.getElementById("handoverNotes").value,
            },
          });
          F.toast(res.message, "success");
          await F.openCaseModal(matchId);
          F.loadCases();
        } catch (err) {
          F.toast(err.message, "error");
        } finally {
          F.setLoading(false);
        }
      });

      document.getElementById("markRecoveredBtn")?.addEventListener("click", async () => {
        try {
          F.setLoading(true, "Closing Digital Case File...");
          const res = await F.api(`/api/cases/${matchId}/recover`, { method: "POST" });
          F.toast(res.message, "success");
          await F.openCaseModal(matchId);
          await F.bootstrap();
          F.loadCases();
        } catch (err) {
          F.toast(err.message, "error");
        } finally {
          F.setLoading(false);
        }
      });

      F.openModal("caseModal");
    } catch (err) {
      F.toast(err.message, "error");
    } finally {
      F.setLoading(false);
    }
  };

  // -------------------- AI INVESTIGATION PANEL --------------------
  F.loadAgentsPanel = async function () {
    try {
      const data = await F.api("/api/agents/status");

      const mini = document.getElementById("miniAgentsList");
      if (mini) {
        mini.innerHTML = data.agents
          .map(
            (a, i) => `
            <div class="mini-agent-item glass-sub">
              <div>
                <strong>Agent ${i + 1}: ${F.esc(a.name)}</strong>
                <small>${F.esc(a.role)}</small>
              </div>
              <span class="agent-status-pill">${F.esc(a.status)}</span>
            </div>
          `
          )
          .join("");
      }

      const grid = document.getElementById("agentsGrid");
      if (grid) {
        grid.innerHTML = data.agents
          .map(
            (a, i) => `
            <div class="agent-card glass-sub">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <span class="small-text text-cyan" style="font-weight:700;">AGENT 0${i + 1}</span>
                <span class="small-text muted">${a.actions_logged} log(s)</span>
              </div>
              <h3 style="font-size:1.12rem;">${F.esc(a.name)}</h3>
              <span class="agent-status-pill">${F.esc(a.status)}</span>
              <p class="small-text muted" style="margin:4px 0 0;">${F.esc(a.responsibility)}</p>
            </div>
          `
          )
          .join("");
      }

      const logsFeed = document.getElementById("agentLogsFeed");
      if (logsFeed) {
        logsFeed.innerHTML = data.logs.length
          ? data.logs
              .map(
                (l) => `
                <div class="log-row">
                  <div>
                    <strong class="${l.status === "flagged" ? "text-rose" : l.status === "warning" ? "text-purple" : "text-cyan"}">${F.esc(l.agent_name)}</strong>
                    <span style="margin-left:8px;">${F.esc(l.summary)}</span>
                  </div>
                  <small class="muted" style="white-space:nowrap;">${F.esc(l.created_at)}</small>
                </div>
              `
              )
              .join("")
          : '<p class="muted small-text">No agent traces logged yet.</p>';
      }
    } catch {
      /* silent */
    }
  };

  // -------------------- MY PROFILE & HISTORY --------------------
  F.loadProfileAndHistory = async function () {
    if (!F.state.user) return;
    const u = F.state.user;
    document.getElementById("profStudentId").value = u.student_id || "";
    document.getElementById("profEmail").value = u.email || "";
    document.getElementById("profFullName").value = u.full_name || "";
    document.getElementById("profDepartment").value = u.department || "";
    document.getElementById("profPhone").value = u.phone || "";
    document.getElementById("profCurrPw").value = "";
    document.getElementById("profNewPw").value = "";

    const list = document.getElementById("myReportsList");
    try {
      const data = await F.api("/api/reports?mine=1");
      if (!data.reports.length) {
        list.innerHTML = '<p class="muted">You have not submitted any lost or found reports yet.</p>';
        return;
      }
      list.innerHTML = data.reports
        .map(
          (r) => `
          <div class="glass-sub" style="padding:14px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
            <div>
              <div style="display:flex;gap:8px;align-items:center;">
                <span class="badge ${r.report_type === "lost" ? "badge-lost" : "badge-found"}">${F.esc(r.report_type)}</span>
                ${statusBadge(r.status)}
                <strong>${F.esc(r.item_name)}</strong>
              </div>
              <small class="muted">${F.esc(r.report_code)} • ${F.esc(r.location_zone)} • ${F.esc(r.event_date)} • ${r.match_count} match(es)</small>
            </div>
            <button class="btn btn-xs btn-outline view-my-rep-btn" data-id="${r.id}">Open</button>
          </div>
        `
        )
        .join("");

      list.querySelectorAll(".view-my-rep-btn").forEach((b) => {
        b.addEventListener("click", () => F.openReportDetail(b.dataset.id));
      });
    } catch (err) {
      list.innerHTML = `<p class="text-rose">${F.esc(err.message)}</p>`;
    }
  };

  // -------------------- EVENT BINDINGS --------------------
  document.addEventListener("DOMContentLoaded", () => {
    ["navReportLostBtn", "heroReportLostBtn"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", () => F.openReportModal("lost"));
    });
    ["navReportFoundBtn", "heroReportFoundBtn"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", () => F.openReportModal("found"));
    });

    document.getElementById("prefillLostBackpackBtn").addEventListener("click", () => prefillBackpack("lost"));
    document.getElementById("prefillFoundBackpackBtn").addEventListener("click", () => prefillBackpack("found"));

    document.getElementById("repImage").addEventListener("change", (e) => {
      const file = e.target.files[0];
      if (!file) return;
      demoGeneratedBlob = null;
      const url = URL.createObjectURL(file);
      document.getElementById("uploadPreviewImg").src = url;
      document.getElementById("uploadFileName").textContent = file.name;
      document.getElementById("uploadPreviewWrap").classList.remove("hidden");
      document.getElementById("uploadPlaceholder").classList.add("hidden");
    });

    document.getElementById("reportForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.target;
      const fd = new FormData(form);
      if ((!fd.get("image") || !fd.get("image").size) && demoGeneratedBlob) {
        const t = fd.get("report_type") || "lost";
        fd.set("image", demoGeneratedBlob, `demo_${t}_backpack.jpg`);
      }

      try {
        F.setLoading(true, "Agent 1 validating & Agent 2 Visual Detective scanning...");
        const res = await F.api("/api/reports", { method: "POST", body: fd });
        F.closeModal("reportModal");
        F.toast(res.message, "success");
        await F.bootstrap();
        if (res.matches_discovered && res.matches_discovered.length) {
          F.switchView("cases");
        }
      } catch (err) {
        F.toast(err.message, "error");
      } finally {
        F.setLoading(false);
      }
    });

    // Search & Filters
    let searchTimer = null;
    document.getElementById("filterSearchInput").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => F.loadReports(), 250);
    });
    ["filterTypeSelect", "filterCategorySelect", "filterZoneSelect", "filterStatusSelect"].forEach((id) => {
      document.getElementById(id).addEventListener("change", () => {
        if (id === "filterZoneSelect") {
          F.state.selectedZone = document.getElementById(id).value;
          F.loadRadar();
        }
        F.loadReports();
      });
    });

    const resetFilters = () => {
      document.getElementById("filterSearchInput").value = "";
      document.getElementById("filterTypeSelect").value = "";
      document.getElementById("filterCategorySelect").value = "all";
      document.getElementById("filterZoneSelect").value = "all";
      document.getElementById("filterStatusSelect").value = "all";
      F.state.selectedZone = "all";
      F.loadRadar();
      F.loadReports();
    };
    document.getElementById("clearFiltersBtn").addEventListener("click", resetFilters);
    document.getElementById("radarResetZoneBtn").addEventListener("click", resetFilters);

    document.getElementById("caseStageFilter").addEventListener("change", () => F.loadCases());
    document.getElementById("caseMineOnly").addEventListener("change", () => F.loadCases());
    document.getElementById("refreshAgentsBtn").addEventListener("click", () => F.loadAgentsPanel());
    document.getElementById("refreshHistoryBtn").addEventListener("click", () => F.loadProfileAndHistory());

    document.getElementById("profileForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        F.setLoading(true, "Updating profile...");
        const res = await F.api("/api/profile", {
          method: "PUT",
          body: {
            full_name: document.getElementById("profFullName").value,
            department: document.getElementById("profDepartment").value,
            phone: document.getElementById("profPhone").value,
            current_password: document.getElementById("profCurrPw").value,
            new_password: document.getElementById("profNewPw").value,
          },
        });
        F.state.user = res.user;
        if (res.demo_auth_token && res.user) {
          F.saveDemoAuthToken(res.user.email, res.demo_auth_token);
        }
        F.syncAuthUI();
        F.toast(res.message, "success");
      } catch (err) {
        F.toast(err.message, "error");
      } finally {
        F.setLoading(false);
      }
    });
  });
})();
