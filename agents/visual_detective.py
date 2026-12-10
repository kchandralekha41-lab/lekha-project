import json
import math
import os
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from PIL import Image, ImageOps
from config import RELATED_CATEGORIES, ZONE_COORDS
from agents.investigator import COLOR_WORDS, tokenize

COLOR_CENTROIDS = [
    ("Black", (25, 25, 30), "#1e293b"),
    ("Charcoal", (75, 80, 92), "#475569"),
    ("Silver / Grey", (165, 172, 184), "#94a3b8"),
    ("White", (238, 240, 244), "#f1f5f9"),
    ("Navy Blue", (28, 52, 110), "#1e3a8a"),
    ("Blue", (45, 115, 225), "#3b82f6"),
    ("Cyan / Teal", (20, 175, 200), "#06b6d4"),
    ("Purple", (130, 75, 220), "#8b5cf6"),
    ("Red", (205, 45, 55), "#ef4444"),
    ("Orange", (230, 125, 40), "#f97316"),
    ("Yellow / Gold", (225, 185, 50), "#eab308"),
    ("Green", (40, 155, 90), "#22c55e"),
    ("Brown / Tan", (145, 95, 60), "#92400e"),
    ("Pink", (225, 100, 165), "#ec4899"),
]


def _closest_color_name(rgb: tuple[float, float, float]) -> tuple[str, str]:
    best_name, best_hex = "Neutral", "#64748b"
    best_dist = float("inf")
    for name, ref, hex_code in COLOR_CENTROIDS:
        d = sum((rgb[i] - ref[i]) ** 2 for i in range(3))
        if d < best_dist:
            best_dist = d
            best_name, best_hex = name, hex_code
    return best_name, best_hex


def optimize_and_save_image(file_storage, dest_path: str) -> None:
    """Resize and compress uploaded image safely without EXIF metadata."""
    img = Image.open(file_storage.stream)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "P"):
        bg = Image.new("RGB", img.size, (15, 23, 42))
        if img.mode == "P":
            img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    img.thumbnail((800, 800), Image.Resampling.LANCZOS)
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    img.save(dest_path, format="JPEG", quality=82, optimize=True)


def extract_image_signature(image_path: str) -> dict:
    """Extract lightweight perceptual dHash, 64-bin RGB histogram, and dominant color."""
    if not image_path or not os.path.exists(image_path):
        return {}
    try:
        with Image.open(image_path) as raw:
            img = raw.convert("RGB")
            w, h = img.size
            aspect = round(w / max(1, h), 3)

            # 1. Perceptual 64-bit dHash (9x8 grayscale)
            small_gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            pixels = list(small_gray.getdata())
            bits = []
            for row in range(8):
                offset = row * 9
                for col in range(8):
                    bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
            dhash = "".join(bits)

            # 2. 64-bin RGB histogram (4x4x4) on central/full image
            thumb = img.resize((64, 64), Image.Resampling.BILINEAR)
            hist = [0.0] * 64
            rgb_pixels = list(thumb.getdata())

            # Focus slightly more on center subject by weighting center pixels 1.5x
            total_w = 0.0
            fg_r, fg_g, fg_b, fg_w = 0.0, 0.0, 0.0, 0.0
            for idx, (r, g, b) in enumerate(rgb_pixels):
                px_x = idx % 64
                px_y = idx // 64
                in_center = 12 <= px_x <= 52 and 12 <= px_y <= 52
                weight = 1.6 if in_center else 0.7
                bin_idx = (r // 64) * 16 + (g // 64) * 4 + (b // 64)
                hist[bin_idx] += weight
                total_w += weight
                if in_center:
                    fg_r += r
                    fg_g += g
                    fg_b += b
                    fg_w += 1.0

            if total_w > 0:
                hist = [round(v / total_w, 5) for v in hist]

            avg_rgb = (fg_r / max(1.0, fg_w), fg_g / max(1.0, fg_w), fg_b / max(1.0, fg_w))
            dom_name, dom_hex = _closest_color_name(avg_rgb)

            return {
                "dhash": dhash,
                "hist": hist,
                "aspect": aspect,
                "dominant_color": dom_name,
                "dominant_hex": dom_hex,
            }
    except Exception:
        return {}


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _dhash_similarity(h1: str, h2: str) -> float:
    if not h1 or not h2 or len(h1) != len(h2):
        return 0.0
    matches = sum(1 for a, b in zip(h1, h2) if a == b)
    return matches / len(h1)


def compute_corpus_idf(reports: list[dict]) -> dict[str, float]:
    """Compute lightweight smoothed IDF weights across all active report texts."""
    n_docs = max(1, len(reports))
    df: Counter[str] = Counter()
    for r in reports:
        blob = " ".join(
            [
                r.get("item_name", ""),
                r.get("description", ""),
                r.get("unique_features", ""),
                r.get("brand_color", ""),
            ]
        )
        for tok in set(tokenize(blob)):
            df[tok] += 1
    return {tok: math.log((n_docs + 1) / (freq + 1)) + 1.0 for tok, freq in df.items()}


class VisualDetectiveAgent:
    """Agent 2: Performs multi-modal image, text, category, date, and location matching."""

    NAME = "Visual Detective"

    def compare_pair(self, lost: dict, found: dict, corpus_idf: dict[str, float] | None = None) -> dict:
        idf = corpus_idf or {}

        # 1. Visual Similarity (Image Signature OR Descriptor Color Fallback)
        lost_sig = json.loads(lost.get("image_signature") or "{}")
        found_sig = json.loads(found.get("image_signature") or "{}")

        lost_colors = {t for t in tokenize(lost.get("brand_color", "") + " " + lost.get("description", "")) if t in COLOR_WORDS}
        found_colors = {t for t in tokenize(found.get("brand_color", "") + " " + found.get("description", "")) if t in COLOR_WORDS}

        if lost_sig.get("hist") and found_sig.get("hist"):
            hist_sim = _cosine_similarity(lost_sig["hist"], found_sig["hist"])
            dhash_sim = _dhash_similarity(lost_sig.get("dhash", ""), found_sig.get("dhash", ""))
            a1, a2 = lost_sig.get("aspect", 1.0), found_sig.get("aspect", 1.0)
            aspect_sim = min(a1, a2) / max(0.01, max(a1, a2))
            visual_raw = 0.55 * hist_sim + 0.35 * dhash_sim + 0.10 * aspect_sim
            # Boost slightly if text colors also match dominant color cues
            if lost_colors and found_colors and (lost_colors & found_colors):
                visual_raw = min(1.0, visual_raw + 0.08)
            visual_score = round(visual_raw * 100, 1)
            visual_mode = "image_biometrics"
        else:
            # Honest descriptor-only visual inference
            if lost_colors and found_colors:
                overlap = len(lost_colors & found_colors) / len(lost_colors | found_colors)
                visual_score = round(35.0 + overlap * 45.0, 1) if overlap > 0 else 15.0
            else:
                visual_score = 30.0
            visual_mode = "descriptor_inferred"

        # 2. Text & Description Similarity (TF-IDF Cosine + Jaccard + SequenceMatcher)
        lost_text = f"{lost.get('item_name', '')} {lost.get('description', '')}"
        found_text = f"{found.get('item_name', '')} {found.get('description', '')}"
        lost_tokens = tokenize(lost_text)
        found_tokens = tokenize(found_text)

        lost_tf = Counter(lost_tokens)
        found_tf = Counter(found_tokens)
        vocab = set(lost_tf.keys()) | set(found_tf.keys())

        if vocab:
            v_l = [lost_tf[t] * idf.get(t, 1.0) for t in vocab]
            v_f = [found_tf[t] * idf.get(t, 1.0) for t in vocab]
            tfidf_sim = _cosine_similarity(v_l, v_f)
            set_l, set_f = set(lost_tokens), set(found_tokens)
            jaccard = len(set_l & set_f) / max(1, len(set_l | set_f))
        else:
            tfidf_sim, jaccard = 0.0, 0.0
            set_l, set_f = set(), set()

        name_seq = SequenceMatcher(
            None,
            (lost.get("item_name") or "").lower(),
            (found.get("item_name") or "").lower(),
        ).ratio()
        text_score = round((0.50 * tfidf_sim + 0.25 * jaccard + 0.25 * name_seq) * 100, 1)

        # 3. Unique Characteristics & Brand/Color Score
        l_feat = set(tokenize(f"{lost.get('unique_features', '')} {lost.get('brand_color', '')} {lost.get('item_name', '')}"))
        f_feat = set(tokenize(f"{found.get('unique_features', '')} {found.get('brand_color', '')} {found.get('item_name', '')}"))
        shared_features = sorted(l_feat & f_feat)
        if l_feat and f_feat:
            feat_overlap = len(shared_features) / max(1, min(len(l_feat), len(f_feat)))
            unique_feature_score = round(min(100.0, feat_overlap * 100), 1)
        else:
            unique_feature_score = 25.0

        # 4. Category Score
        c1, c2 = lost.get("category", ""), found.get("category", "")
        if c1 == c2:
            category_score = 100.0
        elif c2 in RELATED_CATEGORIES.get(c1, set()):
            category_score = 45.0
        else:
            category_score = 0.0

        # 5. Temporal Date Proximity Score
        date_delta_days = 0
        try:
            d_lost = datetime.strptime(lost["event_date"], "%Y-%m-%d").date()
            d_found = datetime.strptime(found["event_date"], "%Y-%m-%d").date()
            date_delta_days = (d_found - d_lost).days
            if date_delta_days >= 0:
                date_score = round(max(20.0, 100.0 - date_delta_days * 4.0), 1)
            elif date_delta_days == -1:
                date_score = 65.0
            else:
                date_score = 10.0
        except Exception:
            date_score = 50.0

        # 6. Campus Location Proximity Score
        z1 = lost.get("location_zone", "")
        z2 = found.get("location_zone", "")
        if z1 == z2:
            location_score = 100.0
            dist_px = 0.0
        elif z1 in ZONE_COORDS and z2 in ZONE_COORDS:
            x1, y1 = ZONE_COORDS[z1]
            x2, y2 = ZONE_COORDS[z2]
            dist_px = math.hypot(x2 - x1, y2 - y1)
            location_score = round(max(15.0, 100.0 * (1.0 - dist_px / 650.0)), 1)
        else:
            dist_px = 300.0
            location_score = 40.0

        # Weighted Overall Confidence Score
        if visual_mode == "image_biometrics":
            confidence = (
                0.24 * visual_score
                + 0.26 * text_score
                + 0.16 * unique_feature_score
                + 0.14 * category_score
                + 0.10 * date_score
                + 0.10 * location_score
            )
        else:
            confidence = (
                0.12 * visual_score
                + 0.32 * text_score
                + 0.18 * unique_feature_score
                + 0.16 * category_score
                + 0.11 * date_score
                + 0.11 * location_score
            )

        shared_all = sorted((set_l | l_feat) & (set_f | f_feat))
        if category_score == 100.0 and len(shared_all) >= 3 and location_score >= 60.0:
            confidence = min(99.2, confidence + 7.5)
        if category_score < 100.0 and text_score < 24.0:
            confidence *= 0.55

        confidence = round(max(0.0, min(99.5, confidence)), 1)

        # Build Explainable AI reasons
        reasons: list[str] = []
        if category_score == 100.0:
            reasons.append(f"Exact category match ({c1}).")
        elif category_score > 0:
            reasons.append(f"Related categories ({c1} ↔ {c2}).")
        else:
            reasons.append(f"Category mismatch ({c1} vs {c2}) lowers confidence.")

        if visual_mode == "image_biometrics":
            l_dom = lost_sig.get("dominant_color", "Unknown")
            f_dom = found_sig.get("dominant_color", "Unknown")
            reasons.append(
                f"Image analysis: {visual_score}% visual similarity (Lost dominant color: {l_dom}, Found: {f_dom})."
            )
        else:
            reasons.append(
                f"Visual score ({visual_score}%) inferred from color/appearance text (one or both reports lack an uploaded photo)."
            )

        if shared_all:
            reasons.append(f"Shared descriptors detected: {', '.join(shared_all[:7])}.")

        if z1 == z2:
            reasons.append(f"Reported in the same campus zone ({z1}).")
        else:
            approx_meters = int(dist_px * 1.4)
            reasons.append(f"Campus proximity: {z1} ↔ {z2} (~{approx_meters}m apart).")

        if date_delta_days >= 0:
            reasons.append(f"Timeline consistent: found {date_delta_days} day(s) after lost date.")
        else:
            reasons.append(f"Timeline note: found date is {abs(date_delta_days)} day(s) earlier than lost date.")

        explanation = {
            "visual_mode": visual_mode,
            "lost_dominant_color": lost_sig.get("dominant_color", ""),
            "lost_dominant_hex": lost_sig.get("dominant_hex", ""),
            "found_dominant_color": found_sig.get("dominant_color", ""),
            "found_dominant_hex": found_sig.get("dominant_hex", ""),
            "matched_keywords": shared_all[:10],
            "date_delta_days": date_delta_days,
            "same_zone": z1 == z2,
            "reasons": reasons,
        }

        return {
            "confidence_score": confidence,
            "visual_score": visual_score,
            "text_score": text_score,
            "category_score": category_score,
            "date_score": date_score,
            "location_score": location_score,
            "unique_feature_score": unique_feature_score,
            "explanation": explanation,
        }
