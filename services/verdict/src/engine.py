from copy import deepcopy


PRESETS = {
    "startup": {"demand_pain": 25, "competition": 20, "differentiation": 20, "feasibility": 15, "risk": 10, "learning": 10},
    "portfolio": {"demand_pain": 15, "competition": 15, "differentiation": 15, "feasibility": 25, "risk": 10, "learning": 20},
    "course_project": {"demand_pain": 10, "competition": 10, "differentiation": 15, "feasibility": 35, "risk": 10, "learning": 20},
}


class VerdictEngine:
    def __init__(self):
        self.dimensions = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]

    def evaluate(self, data):
        goal = data.get("profile_goal", "portfolio")
        weights = data.get("weights") or PRESETS.get(goal, PRESETS["portfolio"])
        thresholds = data.get("thresholds") or {"T_go": 70, "T_no": 50, "floor": 1.5}
        scores = {item["dimension"]: item for item in data["scores"]}
        gates = self._gates(data)

        if gates["evidence"] != "pass":
            verdict = "INSUFFICIENT_EVIDENCE"
        elif gates["feasibility"] != "pass":
            verdict = "NO-GO"
        elif gates["risk"] != "pass":
            verdict = "NO-GO"
        elif gates["duplicate"] != "pass":
            verdict = "NO-GO"
        else:
            weighted = sum(weights[name] * float(scores[name]["score"]) for name in self.dimensions) / 5
            confidences = [float(scores[name]["confidence"]) for name in self.dimensions]
            source_factor = min(1, data["source_count"] / 5)
            confidence = 0.7 * (sum(confidences) / len(confidences)) + 0.3 * source_factor
            floor = float(thresholds["floor"])
            weak_scores = [scores[name]["score"] for name in self.dimensions[:5]]
            weakest = min(self.dimensions[:5], key=lambda name: scores[name]["score"])

            if confidence < 0.5:
                verdict = "INSUFFICIENT_EVIDENCE"
            elif weighted >= thresholds["T_go"] and min(weak_scores) >= floor:
                verdict = "GO"
            elif weighted >= thresholds["T_no"]:
                verdict = "PIVOT"
            else:
                verdict = "NO-GO"

            weighted_value = round(weighted, 2)
            confidence = round(confidence, 3)

        stability = self._stability(data, weights, thresholds)
        score_values = [float(scores[name]["score"]) for name in self.dimensions if name in scores]
        weighted_value = locals().get("weighted_value")
        if weighted_value is None:
            weighted_value = 0.0
        weakest = locals().get("weakest")
        if weakest is None:
            weakest = "competition"

        return {
            "idea_id": data["idea_id"],
            "version": data["version"],
            "run_id": data.get("run_id", "run-local"),
            "verdict": verdict,
            "stability": "BORDERLINE" if stability["flipped"] else "STABLE",
            "score": weighted_value,
            "confidence": confidence if "confidence" in locals() else 0,
            "gates": gates,
            "weights": weights,
            "thresholds": thresholds,
            "scores": [scores[name] for name in self.dimensions if name in scores],
            "weakest_dimension": weakest,
            "what_would_make_go": self.what_if_options(data),
            "sensitivity": stability,
            "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": f"{goal}@v1"},
        }

    def _gates(self, data):
        evidence = "pass" if data["source_count"] >= 3 and data["platform_count"] >= 2 else "fail"
        feasibility = "pass" if data["estimated_hours"] <= data["available_hours"] else "fail"
        risk = "pass" if not data.get("risk_blocker") else "fail"
        duplicate = data.get("duplicate")
        if duplicate and float(duplicate.get("differentiation", 0)) < 3:
            duplicate_gate = "fail"
        else:
            duplicate_gate = "pass"
        return {"evidence": evidence, "feasibility": feasibility, "risk": risk, "duplicate": duplicate_gate}

    def _stability(self, data, weights, thresholds):
        base = self.evaluate_base(data, weights, thresholds)
        flips = 0
        flipped_reasons = []

        for name in self.dimensions:
            changed = deepcopy(weights)
            for sign in (-1, 1):
                moved = changed[name] * (1 + sign * 0.20)
                difference = moved - weights[name]
                changed[name] = moved
                for other in self.dimensions:
                    if other != name:
                        changed[other] = weights[other] - difference * weights[other] / sum(weights[o] for o in self.dimensions if o != name)
                changed_verdict = self.evaluate_base(data, changed, thresholds)
                if changed_verdict != base:
                    flips += 1
                    flipped_reasons.append(f"{name} weight {'+' if sign > 0 else '-'}20%")
                changed = deepcopy(weights)

        least_confident = min(data["scores"], key=lambda item: item["confidence"])["dimension"]
        changed_scores = deepcopy(data)
        score = next(item for item in changed_scores["scores"] if item["dimension"] == least_confident)
        original = score["score"]
        for delta in (-1, 1):
            score["score"] = max(0, min(5, original + delta))
            changed_verdict = self.evaluate_base(changed_scores, weights, thresholds)
            if changed_verdict != base:
                flips += 1
                flipped_reasons.append(f"{least_confident} score {'+' if delta > 0 else '-'}1")
        return {"runs": 14, "flipped": flips, "reasons": flipped_reasons[:5]}

    def evaluate_base(self, data, weights, thresholds):
        gates = self._gates(data)
        if gates["evidence"] != "pass":
            return "INSUFFICIENT_EVIDENCE"
        if gates["feasibility"] != "pass" or gates["risk"] != "pass" or gates["duplicate"] != "pass":
            return "NO-GO"
        scores = {item["dimension"]: item for item in data["scores"]}
        weighted = sum(weights[name] * float(scores[name]["score"]) for name in self.dimensions) / 5
        confidence = 0.7 * sum(float(scores[name]["confidence"]) for name in self.dimensions) / 6
        confidence += 0.3 * min(1, data["source_count"] / 5)
        if confidence < 0.5:
            return "INSUFFICIENT_EVIDENCE"
        if weighted >= thresholds["T_go"] and min(float(scores[name]["score"]) for name in self.dimensions[:5]) >= thresholds["floor"]:
            return "GO"
        if weighted >= thresholds["T_no"]:
            return "PIVOT"
        return "NO-GO"

    def what_if_options(self, data):
        options = []
        scores = {item["dimension"]: item for item in data["scores"]}
        for name in self.dimensions:
            changed = deepcopy(data)
            item = next(item for item in changed["scores"] if item["dimension"] == name)
            item["score"] = min(5, float(item["score"]) + 1)
            verdict = self.evaluate_base(changed, data.get("weights") or PRESETS.get(data["profile_goal"], PRESETS["portfolio"]), data.get("thresholds") or {"T_go": 70, "T_no": 50, "floor": 1.5})
            if verdict == "GO":
                options.append({"change": f"Raise {name} from {scores[name]['score']} to {item['score']}", "new_score": round(sum((data.get('weights') or PRESETS[data['profile_goal']])[n] * float(next(x for x in changed['scores'] if x['dimension'] == n)['score']) for n in self.dimensions) / 5, 1), "new_verdict": "GO"})
        return options[:3]

    def what_if(self, payload):
        changed = deepcopy(payload)
        dimension = payload.get("dimension")
        score = payload.get("score")
        if dimension:
            item = next((item for item in changed["scores"] if item["dimension"] == dimension), None)
            if item:
                item["score"] = score
        return self.evaluate(changed)
