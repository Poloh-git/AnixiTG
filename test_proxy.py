from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

cli = runpy.run_path(str(Path(__file__).with_name("proxy")))


class ProxyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.env = Path(folder.name) / ".env"
        change = patch.dict(cli["main"].__globals__, {"ENV": self.env, "compose": lambda *_: None})
        change.start()
        self.addCleanup(change.stop)

    def invoke(self, *args):
        with patch("sys.argv", ["proxy", *args]), patch("builtins.print"):
            cli["main"]()

    def test_links_and_rotation(self):
        self.invoke("start", "tg.example.org", "--port", "19443")
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        cfg = cli["read_settings"](self.env)
        first, second = cli["links"](cfg).splitlines()
        self.assertTrue(first.startswith("https://t.me/proxy?"))
        self.assertTrue(second.startswith("tg://proxy?"))
        self.assertEqual(urlparse(first).query, urlparse(second).query)
        self.assertEqual(parse_qs(urlparse(first).query), {
            "server": ["tg.example.org"], "port": ["19443"], "secret": ["dd" + cfg["PROXY_SECRET"]]
        })
        self.invoke("start")
        self.assertEqual(cli["read_settings"](self.env), cfg)
        self.invoke("rotate")
        self.assertNotEqual(cli["read_settings"](self.env)["PROXY_SECRET"], cfg["PROXY_SECRET"])

    def test_invalid_settings(self):
        for host in ("127.0.0.1", "localhost", "https://tg.example.org", "tg.example.org:443", "bad&port=1"):
            with self.assertRaises(SystemExit):
                self.invoke("start", host)
        for port in ("65536", "0", "8443/tcp"):
            with self.assertRaises(SystemExit):
                self.invoke("start", "tg.example.org", "--port", port)
        self.assertFalse(self.env.exists())


if __name__ == "__main__":
    unittest.main()
