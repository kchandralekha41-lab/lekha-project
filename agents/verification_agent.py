from difflib import SequenceMatcher
from agents.investigator import tokenize


class OwnershipVerificationAgent:
    """Agent 3: Generates private ownership verification questions and evaluates claimant answers."""

    NAME = "Ownership Verification Agent"

    def generate_questions(self, lost_report: dict, found_report: dict) -> list[dict]:
        """Generate 3 private verification questions without exposing hidden report secrets."""
        category = lost_report.get("category") or found_report.get("category") or "item"
        zone = found_report.get("location_zone") or lost_report.get("location_zone") or "campus"

        q1 = (
            f"Describe any hidden contents, personal items inside, stickers, scratches, or unique markings "
            f"on this {category.lower()} that are not obvious from a quick glance."
        )
        q2 = (
            f"Confirm the exact brand, model, or secondary color/material details of the {category.lower()}."
        )
        q3 = (
            f"Provide a specific detail about the location or timing around {zone} where it was misplaced or found."
        )

        return [
            {"id": "q1", "question": q1, "focus": "private_secret_and_unique_features"},
            {"id": "q2", "question": q2, "focus": "brand_and_color"},
            {"id": "q3", "question": q3, "focus": "location_and_context"},
        ]

    def evaluate_answers(
        self,
        answers: list[str],
        counterpart_report: dict,
        own_report: dict,
    ) -> dict:
        """Score claimant answers against counterpart private_secret, unique_features, brand_color, and location_detail."""
        ans_blob = " ".join(a.strip() for a in answers if a and a.strip())
        ans_tokens = set(tokenize(ans_blob))

        if len(ans_tokens) < 2:
            return {
                "ai_eval_score": 10.0,
                "ai_eval_notes": "Insufficient detail provided in verification answers. Manual review strongly advised.",
                "is_suspicious_claim": True,
            }

        secret_text = counterpart_report.get("private_secret") or ""
        feat_text = counterpart_report.get("unique_features") or ""
        brand_text = counterpart_report.get("brand_color") or ""
        loc_text = f"{counterpart_report.get('location_zone', '')} {counterpart_report.get('location_detail', '')}"

        # Reference tokens weighted by privacy sensitivity
        secret_tokens = set(tokenize(secret_text))
        feat_tokens = set(tokenize(feat_text))
        brand_tokens = set(tokenize(brand_text))
        loc_tokens = set(tokenize(loc_text))
        desc_tokens = set(tokenize(counterpart_report.get("description", "")))

        scores = []
        weights = []
        matched_evidence = []

        if secret_tokens:
            hit = len(ans_tokens & secret_tokens) / len(secret_tokens)
            seq = SequenceMatcher(None, ans_blob.lower(), secret_text.lower()).ratio()
            scores.append(min(100.0, (0.75 * hit + 0.25 * seq) * 120))
            weights.append(0.45)
            matched_evidence.extend(sorted(ans_tokens & secret_tokens))

        if feat_tokens:
            hit = len(ans_tokens & feat_tokens) / len(feat_tokens)
            scores.append(min(100.0, hit * 115))
            weights.append(0.25)
            matched_evidence.extend(sorted(ans_tokens & feat_tokens))

        if brand_tokens:
            hit = len(ans_tokens & brand_tokens) / len(brand_tokens)
            scores.append(min(100.0, hit * 110))
            weights.append(0.15)
            matched_evidence.extend(sorted(ans_tokens & brand_tokens))

        if loc_tokens or desc_tokens:
            ctx = loc_tokens | desc_tokens
            hit = len(ans_tokens & ctx) / max(1, min(len(ctx), 6))
            scores.append(min(100.0, hit * 100))
            weights.append(0.15)
            matched_evidence.extend(sorted(ans_tokens & ctx))

        if weights:
            total_w = sum(weights)
            final_score = sum(s * w for s, w in zip(scores, weights)) / total_w
        else:
            final_score = 50.0

        # Also reward consistency with their own original lost/found report secret if present
        own_secret = set(tokenize(own_report.get("private_secret", "")))
        if own_secret and (ans_tokens & own_secret):
            final_score = min(98.0, final_score + 10.0)

        final_score = round(max(5.0, min(98.0, final_score)), 1)
        unique_hits = list(dict.fromkeys(matched_evidence))[:8]

        if final_score >= 68.0:
            notes = (
                f"High verification alignment ({final_score}%). Claimant matched key hidden/identifying "
                f"cues: {', '.join(unique_hits) if unique_hits else 'consistent details'}."
            )
            suspicious = False
        elif final_score >= 40.0:
            notes = (
                f"Moderate verification alignment ({final_score}%). Matched terms: "
                f"{', '.join(unique_hits) if unique_hits else 'partial overlap'}. Finder/Admin review required."
            )
            suspicious = False
        else:
            notes = (
                f"Low verification alignment ({final_score}%). Answers did not sufficiently match private "
                f"item details. Flagged for strict manual review."
            )
            suspicious = True

        return {
            "ai_eval_score": final_score,
            "ai_eval_notes": notes,
            "is_suspicious_claim": suspicious,
        }
