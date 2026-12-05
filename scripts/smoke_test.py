from __future__ import annotations

import subprocess
import sys

NAMESPACE = "idea-validator"
SERVICES = (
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
)


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False)


def main() -> int:
    for service in SERVICES:
        result = run(
            [
                "kubectl",
                "rollout",
                "status",
                f"deployment/{service}",
                "--namespace",
                NAMESPACE,
                "--timeout=180s",
            ]
        )
        if result.returncode:
            print(result.stderr.strip() or result.stdout.strip(), file=sys.stderr)
            return result.returncode

        pod_result = run(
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
            ]
        )
        pod = pod_result.stdout.strip()
        if pod_result.returncode or not pod:
            print(f"No pod found for {service} in {NAMESPACE}.", file=sys.stderr)
            return pod_result.returncode or 1

        probe = run(
            [
                "kubectl",
                "exec",
                "--namespace",
                NAMESPACE,
                pod,
                "--",
                "python",
                "-c",
                (
                    "import urllib.request; "
                    "response = urllib.request.urlopen("
                    "'http://127.0.0.1:8000/ready', timeout=4); "
                    "assert 200 <= response.status < 300"
                ),
            ]
        )
        if probe.returncode:
            print(
                f"Readiness smoke test failed for {service}: "
                f"{probe.stderr.strip() or probe.stdout.strip()}",
                file=sys.stderr,
            )
            return probe.returncode
        print(f"{service}: ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
