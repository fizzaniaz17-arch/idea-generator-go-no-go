from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from scripts.test_network_policy import _external_https_probe_code

ROOT = Path(__file__).resolve().parents[1]
K8S_DIR = ROOT / "k8s"
APP_SERVICES = {
    "gateway",
    "kb",
    "scorer",
    "verdict",
    "critic",
    "agentops",
    "ideation",
    "niche",
    "orchestrator",
    "tools",
}


def test_network_policy_probe_command_is_valid_python() -> None:
    compile(
        _external_https_probe_code("api.github.com"),
        "<network-policy-probe>",
        "exec",
    )


def load_kubernetes_resources() -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = []
    for path in K8S_DIR.glob("*.yaml"):
        resources.extend(
            document
            for document in yaml.safe_load_all(path.read_text(encoding="utf-8"))
            if document
        )
    return resources


def test_compose_builds_and_checks_every_application() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert APP_SERVICES <= services.keys()
    assert services["gateway"]["environment"]["IDEATION_URL"] == (
        "${IDEATION_URL:-http://ideation:8000}"
    )

    for name in APP_SERVICES:
        service = services[name]
        dockerfile = ROOT / service["build"]["dockerfile"]
        assert dockerfile.is_file()
        assert service["healthcheck"]["test"][0] == "CMD"


def test_kubernetes_deploys_every_application_with_health_and_resources() -> None:
    resources = load_kubernetes_resources()
    deployments = {
        resource["metadata"]["name"]: resource
        for resource in resources
        if resource["kind"] == "Deployment"
    }
    service_names = {
        resource["metadata"]["name"]
        for resource in resources
        if resource["kind"] == "Service"
    }
    assert APP_SERVICES <= deployments.keys()
    assert APP_SERVICES <= service_names

    for name in APP_SERVICES:
        deployment = deployments[name]
        pod_spec = deployment["spec"]["template"]["spec"]
        container = pod_spec["containers"][0]
        assert container["image"].endswith(f"/{name}:v1.0.0")
        assert pod_spec["automountServiceAccountToken"] is False
        assert pod_spec["securityContext"]["runAsNonRoot"] is True
        assert container["startupProbe"]["httpGet"]["path"] == "/health"
        assert container["livenessProbe"]["httpGet"]["path"] == "/health"
        assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
        assert {"requests", "limits"} <= container["resources"].keys()
        assert "ephemeral-storage" in container["resources"]["requests"]
        assert "ephemeral-storage" in container["resources"]["limits"]


def test_gateway_config_includes_ideation_upstream() -> None:
    config = next(
        resource
        for resource in load_kubernetes_resources()
        if resource["kind"] == "ConfigMap"
        and resource["metadata"]["name"] == "app-config"
    )
    assert config["data"]["IDEATION_URL"] == "http://ideation:8000"


def test_storage_workloads_disable_service_account_tokens_and_bound_ephemeral_storage() -> None:
    resources = load_kubernetes_resources()
    workloads = {
        resource["metadata"]["name"]: resource
        for resource in resources
        if resource["kind"] in {"Deployment", "StatefulSet"}
    }

    for name in {"postgres", "redis"}:
        pod_spec = workloads[name]["spec"]["template"]["spec"]
        container = pod_spec["containers"][0]
        assert pod_spec["automountServiceAccountToken"] is False
        assert "ephemeral-storage" in container["resources"]["requests"]
        assert "ephemeral-storage" in container["resources"]["limits"]

def test_hpas_target_cpu_sized_deployments() -> None:
    resources = load_kubernetes_resources()
    deployments = {
        resource["metadata"]["name"]: resource
        for resource in resources
        if resource["kind"] == "Deployment"
    }
    hpas = [
        resource
        for resource in resources
        if resource["kind"] == "HorizontalPodAutoscaler"
    ]
    assert {resource["metadata"]["name"] for resource in hpas} == {
        "gateway",
        "scorer",
        "verdict",
    }
    for hpa in hpas:
        name = hpa["spec"]["scaleTargetRef"]["name"]
        assert name in deployments
        assert hpa["spec"]["minReplicas"] >= 1
        assert hpa["spec"]["maxReplicas"] > hpa["spec"]["minReplicas"]
        assert hpa["spec"]["metrics"][0]["resource"]["name"] == "cpu"
        assert "cpu" in deployments[name]["spec"]["template"]["spec"]["containers"][0][
            "resources"
        ]["requests"]


def test_network_policy_defaults_to_deny_and_limits_public_egress_to_tools() -> None:
    policies = {
        resource["metadata"]["name"]: resource
        for resource in load_kubernetes_resources()
        if resource["kind"] == "NetworkPolicy"
    }
    deny = policies["default-deny-all"]["spec"]
    assert set(deny["policyTypes"]) == {"Ingress", "Egress"}
    assert deny["podSelector"] == {}

    same_namespace = policies["allow-same-namespace"]["spec"]
    assert same_namespace["ingress"]
    assert same_namespace["egress"]
    dns_ports = {
        port["port"]
        for rule in policies["allow-dns"]["spec"]["egress"]
        for port in rule["ports"]
    }
    assert dns_ports == {53}

    public_policy = policies["allow-tools-public-https"]["spec"]
    assert public_policy["podSelector"]["matchLabels"]["app"] == "tools"
    assert {
        port["port"]
        for rule in public_policy["egress"]
        for port in rule["ports"]
    } == {443}
    external_policy_names = {
        name
        for name, policy in policies.items()
        if any(
            "ipBlock" in destination
            for rule in policy["spec"].get("egress", [])
            for destination in rule.get("to", [])
        )
    }
    assert external_policy_names == {"allow-tools-public-https"}
