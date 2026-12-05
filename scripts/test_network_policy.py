from __future__ import annotations

import os
import subprocess
import sys

NAMESPACE = os.environ.get("KUBERNETES_NAMESPACE", "idea-validator")
TEST_HOST = os.environ.get("NETWORK_POLICY_TEST_HOST", "api.github.com")


def _external_https_probe_code(host: str) -> str:
    return (
        "import socket, sys\n"
        f"host = {host!r}\n"
        "try:\n"
        "    socket.getaddrinfo(host, 443)\n"
        "except OSError:\n"
        "    sys.exit(2)\n"
        "try:\n"
        "    socket.create_connection((host, 443), timeout=5).close()\n"
        "except OSError:\n"
        "    sys.exit(3)\n"
        "sys.exit(0)\n"
    )


def get_pod(service: str) -> str:
    result = subprocess.run(
        [
            "kubectl",
            "get",
            "pods",
            "--namespace",
            NAMESPACE,
            "-l",
            f"app={service}",
            "-o",
            "jsonpath={.items[0].metadata.name}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    pod = result.stdout.strip()
    if not pod:
        raise RuntimeError(f"No pod found for {service} in {NAMESPACE}.")
    return pod


def probe_external_https(pod: str, should_be_allowed: bool) -> None:
    connection_script = _external_https_probe_code(TEST_HOST)
    result = subprocess.run(
        [
            "kubectl",
            "exec",
            "--namespace",
            NAMESPACE,
            pod,
            "--",
            "python",
            "-c",
            connection_script,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    expected_returncode = 0 if should_be_allowed else 3
    if result.returncode != expected_returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        expectation = "connect" if should_be_allowed else "be blocked after DNS resolution"
        raise RuntimeError(
            f"Expected {pod} to {expectation} to {TEST_HOST}:443; "
            f"kubectl exec exited {result.returncode}. {detail}"
        )


def main() -> int:
    try:
        gateway_pod = get_pod("gateway")
        tools_pod = get_pod("tools")
        probe_external_https(gateway_pod, should_be_allowed=False)
        print(f"PASS: gateway egress to {TEST_HOST}:443 is denied")
        probe_external_https(tools_pod, should_be_allowed=True)
        print(f"PASS: tools egress to {TEST_HOST}:443 is allowed")
    except (OSError, RuntimeError) as exc:
        print(f"NetworkPolicy test failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
