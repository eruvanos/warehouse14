import socket
import time
from threading import Thread

from flask import Flask
from werkzeug.serving import make_server


class FlaskTestServer(Thread):
    def __init__(self, app: Flask, port=5000):
        super().__init__(daemon=True)
        self.port = port
        self.url = "http://localhost:%s" % self.port
        self._server = make_server("127.0.0.1", port, app, threaded=True)

    @staticmethod
    def get_open_port():
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("", 0))
        s.listen(1)
        port = s.getsockname()[1]
        s.close()
        return port

    def wait(self, timeout=10):
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            try:
                with socket.create_connection(
                    ("127.0.0.1", self.port), timeout=timeout
                ):
                    break
            except OSError:
                time.sleep(0.01)
        else:
            raise Exception("Timeout: Server not available")

    def shutdown_server(self):
        self._server.shutdown()
        self.join(5)

    def run(self):
        self._server.serve_forever()
