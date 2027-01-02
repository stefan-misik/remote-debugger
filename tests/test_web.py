from http.client import HTTPConnection
from importlib.util import find_spec
import socket
import unittest

from fakes import controller
from remote_debugger.config import Config
from remote_debugger.errors import AppError
from remote_debugger.settings import Settings
from remote_debugger.web import WebInterface, is_local
from test_openocd import free_port


class OriginTests(unittest.TestCase):
    def test_only_our_own_page_is_local(self):
        for host, origin, expected in (
            ("localhost:8080", None, True), ("127.0.0.1:8080", "http://127.0.0.1:8080", True),
            ("[::1]:9000", "http://[::1]:9000", True), ("localhost", None, True),
            ("evil.example:8080", None, False), ("localhost:8080", "http://evil.example", False),
            ("localhost:8080", "http://localhost:3000", False), ("localhost:8080", "null", False),
            ("", None, False), ("[", None, False),
        ):
            with self.subTest(host=host, origin=origin):
                self.assertIs(is_local(host, origin), expected)

    def test_port_in_use(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            with self.assertRaisesRegex(AppError, "already in use"):
                WebInterface(other.getsockname()[1]).start(None)


@unittest.skipUnless(find_spec("nicegui"), "needs NiceGUI")
class ServerTests(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        self.app = controller(Settings("st-link", "stm32f4x"), config=Config(web_port=self.port),
                              web=WebInterface(self.port))
        self.app.start()
        self.addCleanup(self.app.close)

    def get(self, path, **headers):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request("GET", path, headers={"Host": f"localhost:{self.port}", **headers})
            response = connection.getresponse()
            return response.status, response.read().decode()
        finally:
            connection.close()

    def test_pages_restart_and_refuse_other_sites(self):
        while self.app.state.task is not None:
            pass
        for _ in range(2):  # Enabling must work again after disabling.
            self.app.enable_web().result(120)
            for path, text in (("/", "STM32F4"), ("/debugger", "Start GDB server"),
                               ("/network", "Scan networks"), ("/flash", "Flash address"),
                               ("/device", "Read diagnostics")):
                with self.subTest(path=path):
                    status, body = self.get(path)
                    self.assertEqual(status, 200)
                    self.assertIn(text, body)
            self.assertEqual(self.get("/", Host="evil.example")[0], 403)
            self.assertEqual(self.get("/", Origin="http://evil.example")[0], 403)
            self.assertEqual(self.get("/docs")[0], 404)
            self.app.disable_web().result(30)
            with self.assertRaises(OSError):
                self.get("/")


if __name__ == "__main__":
    unittest.main()
