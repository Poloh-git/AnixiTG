"""Проверки интеграции без root. Для проверки hostctl укажите ANIXIHOST_REPO."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import anixihost as host


class LinkTest(unittest.TestCase):
    def test_key_lengths(self):
        for size in (16, 32):
            key = secrets.token_hex(size)
            links = host.make_links("proxy.example.org", key).splitlines()
            self.assertEqual(len(links), 2)
            for link in links:
                query = parse_qs(urlparse(link).query)
                self.assertEqual(query, {"server": ["proxy.example.org"], "port": ["8443"],
                                         "secret": ["dd" + key[:32]]})

    def test_invalid_key_or_address(self):
        with self.assertRaises(SystemExit):
            host.make_links("proxy.example.org", "missing")
        with self.assertRaises(SystemExit):
            host.make_links("https://proxy.example.org", secrets.token_hex(32))


@unittest.skipUnless(os.environ.get("ANIXIHOST_REPO"), "Укажите путь к клону AnixiHost")
class HostTest(unittest.TestCase):
    def test_real_compose_transform(self):
        repo = os.environ["ANIXIHOST_REPO"]
        ref = os.getenv("ANIXIHOST_SETUP_REF", "setup")
        slug = "anixitgtest"
        project = {"id": slug, "created_at": "2026-01-01", "repo": "team/AnixiTG", "branch": "main"}
        routes = [{"path": "/", "service": "mtproxy", "port": 8080, "host_port": 39142}]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            registry = folder / slug
            registry.mkdir()
            for name in ("deploy.sh", "compose-transform.jq", "compose-policy.jq"):
                (folder / name).write_bytes(subprocess.check_output(
                    ["git", "-C", repo, "show", f"{ref}:files/libexec/lib/{name}"]))
            with patch.object(host, "LIB", folder / "deploy.sh"):
                host.install_hook()
                first = host.LIB.read_bytes()
                host.install_hook()
                self.assertEqual(host.LIB.read_bytes(), first)
                self.assertIn(host.HOOK.encode(), first)
            model = subprocess.check_output(
                ["docker", "compose", "-p", "ahx-" + slug, "config", "--no-env-resolution", "--format", "json"],
                env={**os.environ, "APP_SECRET": secrets.token_hex(32)})
            policy = subprocess.check_output(["jq", "--arg", "src", os.getcwd(), "--arg", "proj", "ahx-" + slug,
                "--arg", "id", slug, "-f", str(folder / "compose-policy.jq")], input=model)
            self.assertEqual(json.loads(policy), [])
            transformed = subprocess.check_output(["jq", "--arg", "id", slug, "--argjson", "routes", json.dumps(routes),
                "--argjson", "appenv", "{}", "--arg", "inject", "none", "--arg", "cgparent", "ahx-test.slice",
                "--argjson", "limits", "{}", "-f", str(folder / "compose-transform.jq")], input=model)
            (registry / "project.json").write_text(json.dumps(project))
            target = folder / "next.json"

            def apply(authorized):
                target.write_bytes(transformed)
                result = subprocess.run(["bash", "-c",
                    'set -eu; AH_REG=$1; w=$1; id=$2; next=$1/next.json; dlog(){ :; }; dfail(){ :; };\n'
                    'apply_hook(){\n' + host.HOOK + '}\napply_hook', "test", work, slug],
                    capture_output=True)
                self.assertEqual(result.returncode == 0, authorized, result.stderr.decode())
                return json.loads(target.read_text())["services"]["mtproxy"]["ports"]

            self.assertEqual([p["host_ip"] for p in apply(True)], ["127.0.0.1"])
            grant = registry / host.GRANT
            grant.write_text(json.dumps(host.grant_data(project)))
            ports = apply(True)
            self.assertEqual([(p["host_ip"], p["target"], p["published"]) for p in ports],
                             [("127.0.0.1", 8080, "39142"), ("0.0.0.0", 8443, "8443")])
            subprocess.run(["docker", "compose", "-f", str(target), "config", "-q"], check=True)
            grant.write_text(json.dumps({**project, "repo": "another/project"}))
            self.assertEqual(len(apply(False)), 1)
            grant.unlink()
            self.assertEqual(len(apply(True)), 1)


if __name__ == "__main__":
    unittest.main()
