"""MTProxy и отдельная HTTP-проверка для маршрута AnixiHost."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import threading

import mtprotoproxy as proxy


class Status(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/healthz"):
            self.send_response(404)
            self.end_headers()
            return
        try:
            with socket.create_connection(("127.0.0.1", 8443), timeout=1):
                pass
            code, state = 200, b'{"service":"AnixiTG","listening":true}\n'
        except OSError:
            code, state = 503, b'{"service":"AnixiTG","listening":false}\n'
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(state)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(state)

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


class StatusServer(HTTPServer):
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(3)
        return sock, addr


if __name__ == "__main__":
    # Для прямого IPv4-соединения определять внешний IP и печатать
    # персональные ссылки в Docker-логах не требуется.
    proxy.init_ip_info = lambda: None
    proxy.print_tg_info = lambda: None
    with StatusServer(("0.0.0.0", 8080), Status) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        proxy.main()
