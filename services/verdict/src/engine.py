from copy import deepcopy
from pathlib import Path

import yaml


DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
GATED_DIMENSIONS = DIMENSIONS[:5]
PRESETS = {
    "startup": {
        "demand_pain": 25,
        "competition": 20,
        "differentiation": 20,
        "feasibility": 15,
        "risk": 15,
        "learning": 5,
    },
    "portfolio": {
        "demand_pain": 15,
        "competition": 15,
        "differentiation": 15,
        "feasibility": 25,
        "risk": 10,
        "learning": 20,
    },
    "course_project": {
        "demand_pain": 10,
        "competition": 10,
        "differentiation": 15,
        "feasibility": 35,
        "risk": 10,
        "learning": 20,
    },
}
DEFAULT_THRESHOLDS = {"T_go": 70.0, "T_no": 50.0, "floor": 1.5}
CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "verdict.yaml"


def _load_configured_presets():
    if not CONFIG_PATH.exists():
        return PRESETS, DEFAULT_THRESHOLDS
    with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file) or {}
    thresholds = {
        "T_go": float(config.get("T_go", DEFAULT_THRESHOLDS["T_go"])),
        "T_no": float(config.get("T_no", DEFAULT_THRESHOLDS["T_no"])),
        "floor": float(config.get("floor", DEFAULT_THRESHOLDS["floor"])),
    }
    presets = {goal: dict(weights) for goal, weights in PRESETS.items()}
    for goal, weights in (config.get("weights") or {}).items():
        if goal in presets and set(weights) == set(DIMENSIONS):
            presets[goal] = {name: float(weights[name]) for name in DIMENSIONS}
    return presets, thresholds


PRESETS, CONFIGURED_THRESHOLDS = _load_configured_presets()


class VerdictEngine:
    """Deterministic verdict rules; scorer output never controls verdict logic."""

    def evaluate(self, data):
        self._validate_input(data)
        goal = data.get("profile_goal")
        default_weights = PRESETS.get(goal) or {dimension: 1 for dimension in DIMENSIONS}
        weights = self._weights(data.get("weights") or default_weights)
        thresholds = self._thresholds(data.get("thresholds") or CONFIGURED_THRESHOLDS)
        scores = {item["dimension"]: item for item in data["scores"]}
        gates = self._gates(data, scores)
        score = self._weighted_score(scores, weights)
        confidence = self._confidence(scores, data["source_count"])
        verdict = self._verdict(gates, scores, score, confidence, thresholds)
        weakest = min(GATED_DIMENSIONS, key=lambda name: float(scores[name]["score"]))
        sensitivity = self._stability(data, weights, thresholds, verdict)
        what_would_make_go = self.what_if_options(data, weights, thresholds)

        return {
            "idea_id": data["idea_id"],
            "version": data.get("version", 1),
            "run_id": data.get("run_id", "run-local"),
            "verdict": verdict,
            "stability": "BORDERLINE" if sensitivity["flipped"] else "STABLE",
            "score": round(score, 2),
            "confidence": round(confidence, 3),
            "gates": gates,
            "gate_reasons": self._gate_reasons(data, gates),
            "weights": weights,
            "thresholds": thresholds,
            "scores": [scores[name] for name in DIMENSIONS],
            "weakest_dimension": weakest,
            "what_would_make_go": what_would_make_go,
            "sensitivity": sensitivity,
            "versions": {
                "engine": "m11@v1",
                "rubrics": data.get("rubric_version", "r5"),
                "profile_weights": f"{goal or 'balanced'}@v1",
            },
        }

    @staticmethod
    def _validate_input(data):
        required = (
            "idea_id",
            "scores",
            "source_count",
            "platform_count",
            "estimated_hours",
            "available_hours",
        )
        missing = [field for field in required if field not in data]
        if missing:
            raise ValueError(f"Missing required verdict input fields: {', '.join(missing)}")
        scores = data["scores"]
        if not isinstance(scores, list):
            raise ValueError("scores must be a list")
        score_dimensions = [item.get("dimension") for item in scores]
        if len(score_dimensions) != len(DIMENSIONS) or set(score_dimensions) != set(DIMENSIONS):
            raise ValueError("Exactly one score for each of the six dimensions is required")
        for item in scores:
            score = float(item["score"])
            confidence = float(item["confidence"])
            if not 0 <= score <= 5:
                raise ValueError(f"Score for {item['dimension']} must be between 0 and 5")
            if not 0 <= confidence <= 1:
                raise ValueError(f"Confidence for {item['dimension']} must be between 0 and 1")
        if data["source_count"] < 0 or data["platform_count"] < 0:
            raise ValueError("Evidence counts cannot be negative")
        if any(
            value is not None and value < 0
            for value in (data["estimated_hours"], data["available_hours"])
        ):
            raise ValueError("Hour estimates cannot be negative")

    @staticmethod
    def _weights(weights):
        if set(weights) != set(DIMENSIONS):
            raise ValueError("Weights must contain all six dimensions")
        normalized = {name: float(weights[name]) for name in DIMENSIONS}
        if any(value < 0 for value in normalized.values()):
            raise ValueError("Weights cannot be negative")
        total = sum(normalized.values())
        if total <= 0:
            raise ValueError("At least one weight must be positive")
        return {name: value * 100 / total for name, value in normalized.items()}

    @staticmethod
    def _thresholds(thresholds):
        merged = {**CONFIGURED_THRESHOLDS, **thresholds}
        merged = {key: float(merged[key]) for key in DEFAULT_THRESHOLDS}
        if not 0 <= merged["T_no"] <= merged["T_go"] <= 100:
            raise ValueError("Thresholds must satisfy 0 <= T_no <= T_go <= 100")
        if not 0 <= merged["floor"] <= 5:
            raise ValueError("floor must be between 0 and 5")
        return merged

    @staticmethod
    def _weighted_score(scores, weights):
        return sum(weights[name] * float(scores[name]["score"]) for name in DIMENSIONS) / 5

    @staticmethod
    def _confidence(scores, source_count):
        mean_confidence = sum(float(scores[name]["confidence"]) for name in DIMENSIONS) / len(DIMENSIONS)
        return 0.7 * mean_confidence + 0.3 * min(1.0, source_count / 5)

    @staticmethod
    def _gates(data, scores):
        differentiation = float(scores["differentiation"]["score"])
        duplicate = data.get("duplicate")
        duplicate_detected = bool(duplicate and duplicate.get("detected", True))
        if data["estimated_hours"] is None or data["available_hours"] is None:
            feasibility = "unknown"
        else:
            feasibility = "pass" if data["estimated_hours"] <= data["available_hours"] else "fail"
        return {
            "evidence": "pass" if data["source_count"] >= 3 and data["platform_count"] >= 2 else "fail",
            "feasibility": feasibility,
            "risk": "fail" if data.get("risk_blocker") else "pass",
            "duplicate": "fail" if duplicate_detected and differentiation < 3 else "pass",
        }

    @staticmethod
    def _gate_reasons(data, gates):
        reasons = {}
        if gates["evidence"] == "fail":
            reasons["evidence"] = (
                f"Need at least 3 independent sources across 2 platforms; received "
                f"{data['source_count']} source(s) across {data['platform_count']} platform(s)."
            )
        if gates["feasibility"] == "fail":
            gap = data["estimated_hours"] - data["available_hours"]
            reasons["feasibility"] = (
                f"Estimated work exceeds available time by {gap:g} hours."
            )
        elif gates["feasibility"] == "unknown":
            reasons["feasibility"] = (
                "Provide both a build-hour estimate and the student's available hours "
                "before assessing feasibility."
            )
        if gates["risk"] == "fail":
            reasons["risk"] = str(data["risk_blocker"])
        if gates["duplicate"] == "fail":
            duplicate = data.get("duplicate") or {}
            reasons["duplicate"] = f"Too similar to existing product: {duplicate.get('name', 'unnamed product')}."
        return reasons

    @staticmethod
    def _verdict(gates, scores, score, confidence, thresholds):
        if gates["evidence"] != "pass" or gates["feasibility"] == "unknown":
            return "INSUFFICIENT_EVIDENCE"
        if gates["feasibility"] != "pass" or gates["risk"] != "pass" or gates["duplicate"] != "pass":
            return "NO-GO"
        if confidence < 0.5:
            return "INSUFFICIENT_EVIDENCE"
        floor_breach = any(float(scores[name]["score"]) < thresholds["floor"] for name in GATED_DIMENSIONS)
        if score >= thresholds["T_go"] and not floor_breach:
            return "GO"
        if score >= thresholds["T_no"]:
            return "PIVOT"
        return "NO-GO"

    def _stability(self, data, weights, thresholds, baseline_verdict):
        flips = []
        for name in DIMENSIONS:
            original_weight = weights[name]
            remaining_total = 100 - original_weight
            for sign in (-1, 1):
                changed = dict(weights)
                moved = original_weight * (1 + sign * 0.2)
                difference = moved - original_weight
                changed[name] = moved
                if remaining_total:
                    for other in DIMENSIONS:
                        if other != name:
                            changed[other] = weights[other] - difference * weights[other] / remaining_total
                result = self._verdict_for(data, changed, thresholds)
                if result != baseline_verdict:
                    flips.append(f"{name} weight {'+' if sign > 0 else '-'}20%")

        least_confident = min(data["scores"], key=lambda item: float(item["confidence"]))
        for delta in (-1, 1):
            changed_data = deepcopy(data)
            changed_score = next(
                item for item in changed_data["scores"]
                if item["dimension"] == least_confident["dimension"]
            )
            changed_score["score"] = max(0, min(5, float(changed_score["score"]) + delta))
            if self._verdict_for(changed_data, weights, thresholds) != baseline_verdict:
                flips.append(
                    f"{least_confident['dimension']} score {'+' if delta > 0 else '-'}1"
                )
        return {"runs": 14, "flipped": len(flips), "reasons": flips[:5]}

    def _verdict_for(self, data, weights, thresholds):
        scores = {item["dimension"]: item for item in data["scores"]}
        gates = self._gates(data, scores)
        return self._verdict(
            gates,
            scores,
            self._weighted_score(scores, weights),
            self._confidence(scores, data["source_count"]),
            thresholds,
        )

    def what_if_options(self, data, weights=None, thresholds=None):
        default_weights = PRESETS.get(data.get("profile_goal")) or {
            dimension: 1 for dimension in DIMENSIONS
        }
        weights = weights or self._weights(data.get("weights") or default_weights)
        thresholds = thresholds or self._thresholds(data.get("thresholds") or DEFAULT_THRESHOLDS)
        current = self._verdict_for(data, weights, thresholds)
        if current == "GO":
            return []

        options = []
        for dimension in DIMENSIONS:
            old_score = float(next(item for item in data["scores"] if item["dimension"] == dimension)["score"])
            low, high = old_score, 5.0
            if self._score_change_verdict(data, weights, thresholds, dimension, high) != "GO":
                continue
            for _ in range(24):
                middle = (low + high) / 2
                if self._score_change_verdict(data, weights, thresholds, dimension, middle) == "GO":
                    high = middle
                else:
                    low = middle
            new_score = round(high, 2)
            changed = deepcopy(data)
            changed_item = next(item for item in changed["scores"] if item["dimension"] == dimension)
            changed_item["score"] = new_score
            options.append({
                "change": f"Raise {dimension} from {old_score:g} to {new_score:g}",
                "dimension": dimension,
                "old_score": old_score,
                "new_score": new_score,
                "new_verdict": "GO",
                "score": round(self._weighted_score(
                    {item["dimension"]: item for item in changed["scores"]}, weights
                ), 2),
            })
        return sorted(options, key=lambda option: option["new_score"] - option["old_score"])[:3]

    def _score_change_verdict(self, data, weights, thresholds, dimension, value):
        changed = deepcopy(data)
        item = next(item for item in changed["scores"] if item["dimension"] == dimension)
        item["score"] = value
        return self._verdict_for(changed, weights, thresholds)

    def what_if(self, payload):
        self._validate_input(payload)
        dimension = payload.get("dimension")
        if dimension not in DIMENSIONS:
            raise ValueError("A valid score dimension is required")
        score = float(payload.get("score"))
        if not 0 <= score <= 5:
            raise ValueError("What-if score must be between 0 and 5")
        changed = deepcopy(payload)
        item = next(item for item in changed["scores"] if item["dimension"] == dimension)
        item["score"] = score
        changed["version"] = payload.get("version", 1) + 1
        return self.evaluate(changed)
