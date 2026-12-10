import re
from datetime import date, datetime
from config import CATEGORIES, CAMPUS_ZONES

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "was", "are", "were", "it", "this", "that",
    "my", "i", "lost", "found", "item", "near", "around", "inside", "has",
    "have", "had", "very", "some", "little", "small", "big", "one", "two",
    "please", "help", "return", "if", "anyone", "sees", "saw", "left",
}

COLOR_WORDS = {
    "black", "white", "blue", "navy", "cyan", "red", "crimson", "maroon",
    "green", "olive", "yellow", "gold", "orange", "purple", "violet", "pink",
    "brown", "tan", "beige", "grey", "gray", "silver", "metallic", "teal",
}

HIGH_VALUE_TERMS = {
    "laptop", "macbook", "iphone", "phone", "smartphone", "ipad", "tablet",
    "wallet", "cash", "passport", "camera", "airpods", "headphones", "watch",
}

SPAM_PATTERNS = [
    r"https?://", r"www\.", r"bit\.ly", r"crypto", r"free\s+money",
    r"claim\s+prize", r"click\s+here", r"whatsapp\s+me", r"telegram\s+@",
]

VALID_ZONES = {z["name"] for z in CAMPUS_ZONES}


def tokenize(text: str) -> list[str]:
    """Normalize text into meaningful lowercase tokens."""
    if not text:
        return []
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    tokens = [t for t in cleaned.split() if len(t) > 1 and t not in STOPWORDS]
    # Simple plural normalization for better matching (e.g. zippers -> zipper)
    normalized = []
    for t in tokens:
        if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
            normalized.append(t[:-1])
        else:
            normalized.append(t)
    return normalized


class ReportInvestigatorAgent:
    """Agent 1: Validates report details, extracts structured attributes, and detects suspicious reports."""

    NAME = "Report Investigator"

    def validate_report(self, data: dict) -> tuple[bool, str]:
        report_type = (data.get("report_type") or "").strip().lower()
        if report_type not in {"lost", "found"}:
            return False, "Report type must be 'lost' or 'found'."

        item_name = (data.get("item_name") or "").strip()
        if len(item_name) < 3 or len(item_name) > 120:
            return False, "Item name must be between 3 and 120 characters."

        category = (data.get("category") or "").strip()
        if category not in CATEGORIES:
            return False, "Please select a valid item category."

        description = (data.get("description") or "").strip()
        if len(description) < 10 or len(description) > 1200:
            return False, "Description must be between 10 and 1200 characters."

        event_date = (data.get("event_date") or "").strip()
        try:
            datetime.strptime(event_date, "%Y-%m-%d")
        except ValueError:
            return False, "Please provide a valid date in YYYY-MM-DD format."

        location_zone = (data.get("location_zone") or "").strip()
        if location_zone not in VALID_ZONES:
            return False, "Please select a valid campus location zone."

        return True, ""

    def investigate(self, report_data: dict, existing_user_reports: list[dict] | None = None) -> dict:
        """Extract structured attributes and run suspicious-report heuristics."""
        combined_text = " ".join(
            [
                report_data.get("item_name", ""),
                report_data.get("description", ""),
                report_data.get("unique_features", ""),
                report_data.get("brand_color", ""),
                report_data.get("location_detail", ""),
            ]
        )
        tokens = tokenize(combined_text)
        unique_tokens = list(dict.fromkeys(tokens))
        detected_colors = [t for t in unique_tokens if t in COLOR_WORDS]

        # Suspicious Report Detection heuristics
        suspicion_score = 0
        reasons: list[str] = []

        # 1. Future date check
        try:
            ev_date = datetime.strptime(report_data["event_date"], "%Y-%m-%d").date()
            if ev_date > date.today():
                suspicion_score += 45
                reasons.append("Event date is set in the future.")
        except Exception:
            suspicion_score += 30
            reasons.append("Unparseable event date.")

        # 2. Spam / phishing text patterns
        lower_blob = combined_text.lower()
        for pat in SPAM_PATTERNS:
            if re.search(pat, lower_blob):
                suspicion_score += 55
                reasons.append("Contains external link or promotional spam phrase.")
                break

        # 3. Very vague description on high-value items
        desc_len = len((report_data.get("description") or "").strip())
        if desc_len < 20 and any(hv in lower_blob for hv in HIGH_VALUE_TERMS):
            suspicion_score += 25
            reasons.append("High-value item reported with unusually vague description.")

        # 4. Excessive punctuation / caps spam
        if re.search(r"([!?])\1{3,}", combined_text):
            suspicion_score += 20
            reasons.append("Excessive repeated punctuation detected.")

        # 5. Near-duplicate rapid submission by same user
        if existing_user_reports:
            new_name = (report_data.get("item_name") or "").strip().lower()
            new_type = report_data.get("report_type")
            for prev in existing_user_reports:
                if (
                    prev.get("report_type") == new_type
                    and (prev.get("item_name") or "").strip().lower() == new_name
                    and prev.get("event_date") == report_data.get("event_date")
                    and prev.get("status") == "active"
                ):
                    suspicion_score += 50
                    reasons.append("Potential duplicate of an already active report by the same user.")
                    break

        suspicion_score = min(100, suspicion_score)
        suspicious_flag = 1 if suspicion_score >= 45 else 0

        extracted = {
            "tokens": unique_tokens,
            "colors": detected_colors,
            "token_count": len(unique_tokens),
            "has_unique_features": bool((report_data.get("unique_features") or "").strip()),
            "has_private_secret": bool((report_data.get("private_secret") or "").strip()),
        }

        if suspicious_flag:
            summary = (
                f"Investigated '{report_data.get('item_name')}'. Extracted {len(unique_tokens)} "
                f"descriptors. FLAGGED for review (suspicion score {suspicion_score}/100)."
            )
            status = "flagged"
        else:
            summary = (
                f"Validated '{report_data.get('item_name')}' in {report_data.get('location_zone')}. "
                f"Extracted {len(unique_tokens)} keywords & {len(detected_colors)} color cues."
            )
            status = "completed"

        return {
            "extracted_tokens": extracted,
            "suspicious_flag": suspicious_flag,
            "suspicion_score": suspicion_score,
            "suspicion_reason": " ".join(reasons),
            "log_status": status,
            "log_summary": summary,
            "log_details": {
                "colors_detected": detected_colors,
                "keywords_sample": unique_tokens[:12],
                "suspicion_score": suspicion_score,
                "suspicion_reasons": reasons,
            },
        }
