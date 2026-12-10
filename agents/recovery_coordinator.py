from database import now_iso


class RecoveryCoordinatorAgent:
    """Agent 4: Manages notifications, Digital Detective Case Files, and recovery workflow."""

    NAME = "Recovery Coordinator"

    def send_notification(
        self,
        conn,
        user_id: int,
        title: str,
        message: str,
        notif_type: str = "info",
        related_case_code: str = "",
    ) -> None:
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, notif_type, related_case_code, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, title, message, notif_type, related_case_code, now_iso()),
        )

    def notify_match_discovered(
        self,
        conn,
        lost_report: dict,
        found_report: dict,
        case_code: str,
        confidence_score: float,
    ) -> None:
        self.send_notification(
            conn,
            lost_report["user_id"],
            f"AI Match Found ({confidence_score}%)",
            f"Case {case_code}: Your lost '{lost_report['item_name']}' matched a found '{found_report['item_name']}' near {found_report['location_zone']}. Complete Ownership Verification to proceed.",
            notif_type="match",
            related_case_code=case_code,
        )
        if found_report["user_id"] != lost_report["user_id"]:
            self.send_notification(
                conn,
                found_report["user_id"],
                f"Potential Owner Matched ({confidence_score}%)",
                f"Case {case_code}: The '{found_report['item_name']}' you reported matched a lost report ('{lost_report['item_name']}'). Awaiting owner verification.",
                notif_type="match",
                related_case_code=case_code,
            )

    def notify_verification_submitted(
        self,
        conn,
        finder_user_id: int,
        claimant_name: str,
        case_code: str,
        ai_eval_score: float,
    ) -> None:
        self.send_notification(
            conn,
            finder_user_id,
            "Ownership Verification Submitted",
            f"Case {case_code}: {claimant_name} answered the verification challenge (AI alignment: {ai_eval_score}%). Review and approve to unlock handover.",
            notif_type="verification",
            related_case_code=case_code,
        )

    def notify_verification_decision(
        self,
        conn,
        claimant_user_id: int,
        case_code: str,
        approved: bool,
        notes: str = "",
    ) -> None:
        if approved:
            self.send_notification(
                conn,
                claimant_user_id,
                "Ownership Verified!",
                f"Case {case_code}: Your ownership claim was approved! Handover coordination is now unlocked.",
                notif_type="recovery",
                related_case_code=case_code,
            )
        else:
            self.send_notification(
                conn,
                claimant_user_id,
                "Verification Not Approved",
                f"Case {case_code}: Ownership verification was declined. {notes}".strip(),
                notif_type="alert",
                related_case_code=case_code,
            )

    def notify_handover_or_recovered(
        self,
        conn,
        lost_user_id: int,
        found_user_id: int,
        case_code: str,
        stage: str,
        handover_location: str = "",
        handover_time: str = "",
    ) -> None:
        if stage == "handover_scheduled":
            title = "Handover Scheduled"
            msg = f"Case {case_code}: Meet at {handover_location} ({handover_time}) to complete item return."
        elif stage == "recovered":
            title = "Item Recovered — Case Closed!"
            msg = f"Case {case_code}: Item has been successfully returned to its rightful owner. Every lost item has a way back home!"
        else:
            return

        self.send_notification(conn, lost_user_id, title, msg, notif_type="recovery", related_case_code=case_code)
        if found_user_id != lost_user_id:
            self.send_notification(conn, found_user_id, title, msg, notif_type="recovery", related_case_code=case_code)
