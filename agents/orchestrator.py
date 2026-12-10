import json
from database import now_iso
from agents.investigator import ReportInvestigatorAgent
from agents.visual_detective import VisualDetectiveAgent, compute_corpus_idf
from agents.verification_agent import OwnershipVerificationAgent
from agents.recovery_coordinator import RecoveryCoordinatorAgent

MATCH_THRESHOLD = 48.0

investigator = ReportInvestigatorAgent()
visual_detective = VisualDetectiveAgent()
verification_agent = OwnershipVerificationAgent()
recovery_coordinator = RecoveryCoordinatorAgent()


def log_agent_action(
    conn,
    agent_name: str,
    status: str,
    summary: str,
    details: dict | None = None,
    report_id: int | None = None,
    match_id: int | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO agent_logs (report_id, match_id, agent_name, status, summary, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            report_id,
            match_id,
            agent_name,
            status,
            summary,
            json.dumps(details or {}),
            now_iso(),
        ),
    )


def _next_case_code(conn) -> str:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS nxt FROM matches").fetchone()
    return f"CASE-FD-{row['nxt']:04d}"


def run_matching_for_report(conn, report_id: int) -> list[dict]:
    """Run Agent 2 (Visual Detective) and Agent 4 (Recovery Coordinator) for a target report."""
    target = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not target:
        return []
    target_dict = dict(target)

    all_reports = [dict(r) for r in conn.execute("SELECT * FROM reports WHERE status != 'closed'").fetchall()]
    corpus_idf = compute_corpus_idf(all_reports)

    opposite_type = "found" if target_dict["report_type"] == "lost" else "lost"
    candidates = [
        r for r in all_reports
        if r["report_type"] == opposite_type
        and r["id"] != target_dict["id"]
        and r["status"] in ("active", "matched", "verifying")
    ]

    discovered_matches = []
    best_score = 0.0

    for cand in candidates:
        lost_r = target_dict if target_dict["report_type"] == "lost" else cand
        found_r = cand if target_dict["report_type"] == "lost" else target_dict

        # Skip if lost and found belong to same user unless demo/testing? Better: allow matching even in single-browser demo, or keep allowed with note.
        # Allowing same-user match makes single-user testing smooth, while real two-student scenario also works!
        result = visual_detective.compare_pair(lost_r, found_r, corpus_idf)
        conf = result["confidence_score"]
        if conf > best_score:
            best_score = conf

        if conf >= MATCH_THRESHOLD:
            existing = conn.execute(
                "SELECT * FROM matches WHERE lost_report_id = ? AND found_report_id = ?",
                (lost_r["id"], found_r["id"]),
            ).fetchone()

            now = now_iso()
            if existing:
                match_id = existing["id"]
                case_code = existing["case_code"]
                conn.execute(
                    """
                    UPDATE matches
                    SET confidence_score = ?, visual_score = ?, text_score = ?,
                        category_score = ?, date_score = ?, location_score = ?,
                        unique_feature_score = ?, explanation_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        conf,
                        result["visual_score"],
                        result["text_score"],
                        result["category_score"],
                        result["date_score"],
                        result["location_score"],
                        result["unique_feature_score"],
                        json.dumps(result["explanation"]),
                        now,
                        match_id,
                    ),
                )
            else:
                case_code = _next_case_code(conn)
                cur = conn.execute(
                    """
                    INSERT INTO matches (
                        case_code, lost_report_id, found_report_id, confidence_score,
                        visual_score, text_score, category_score, date_score,
                        location_score, unique_feature_score, explanation_json,
                        recovery_stage, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ai_matched', ?, ?)
                    """,
                    (
                        case_code,
                        lost_r["id"],
                        found_r["id"],
                        conf,
                        result["visual_score"],
                        result["text_score"],
                        result["category_score"],
                        result["date_score"],
                        result["location_score"],
                        result["unique_feature_score"],
                        json.dumps(result["explanation"]),
                        now,
                        now,
                    ),
                )
                match_id = cur.lastrowid

                # Update report statuses from active -> matched
                conn.execute(
                    "UPDATE reports SET status = 'matched' WHERE id IN (?, ?) AND status = 'active'",
                    (lost_r["id"], found_r["id"]),
                )

                # Agent 3 blueprint log
                questions = verification_agent.generate_questions(lost_r, found_r)
                log_agent_action(
                    conn,
                    verification_agent.NAME,
                    "completed",
                    f"Prepared {len(questions)} private ownership verification prompts for {case_code}.",
                    {"questions_count": len(questions), "case_code": case_code},
                    report_id=target_dict["id"],
                    match_id=match_id,
                )

                # Agent 4 creates case & dispatches notifications
                recovery_coordinator.notify_match_discovered(conn, lost_r, found_r, case_code, conf)
                log_agent_action(
                    conn,
                    recovery_coordinator.NAME,
                    "completed",
                    f"Opened Digital Case File {case_code} ({conf}% match) and notified both reporters.",
                    {"case_code": case_code, "confidence": conf},
                    report_id=target_dict["id"],
                    match_id=match_id,
                )

            discovered_matches.append({"match_id": match_id, "case_code": case_code, "confidence_score": conf})

    # Log Agent 2 summary
    log_agent_action(
        conn,
        visual_detective.NAME,
        "completed",
        (
            f"Analyzed '{target_dict['item_name']}' against {len(candidates)} counterpart report(s). "
            f"Found {len(discovered_matches)} match(es) ≥ {MATCH_THRESHOLD}% (top score: {round(best_score, 1)}%)."
        ),
        {
            "candidates_scanned": len(candidates),
            "matches_found": len(discovered_matches),
            "top_score": round(best_score, 1),
        },
        report_id=target_dict["id"],
    )

    return discovered_matches


def run_full_scan(conn) -> dict:
    """Re-run Visual Detective across all active/matched lost reports."""
    lost_reports = conn.execute(
        "SELECT id FROM reports WHERE report_type = 'lost' AND status IN ('active', 'matched', 'verifying')"
    ).fetchall()
    total_matches = 0
    for row in lost_reports:
        found = run_matching_for_report(conn, row["id"])
        total_matches += len(found)
    return {"scanned_lost_reports": len(lost_reports), "matches_evaluated": total_matches}
