import socket
import socketserver
import threading

from django.test import SimpleTestCase

from judge.bridge.server import Server


class HoldingHandler(socketserver.BaseRequestHandler):
    """Stays connected like a judge does, until the client goes away."""
    started = threading.Event()
    thread = None

    def handle(self):
        type(self).thread = threading.current_thread()
        type(self).started.set()
        self.request.recv(1)


class BridgeServerStopTest(SimpleTestCase):
    def test_stops_while_a_judge_is_connected(self):
        server = Server([('127.0.0.1', 0)], HoldingHandler)
        port = server.servers[0].server_address[1]
        serving = threading.Thread(target=server.serve_forever)
        serving.start()
        client = socket.create_connection(('127.0.0.1', port))
        try:
            self.assertTrue(HoldingHandler.started.wait(5))
            # A connected judge must not keep the process alive after SIGTERM.
            self.assertTrue(HoldingHandler.thread.daemon)
            server.shutdown()
            serving.join(5)
            self.assertFalse(serving.is_alive())
            # The listening socket is closed: a new judge cannot connect to a stopped bridge.
            with self.assertRaises(OSError):
                socket.create_connection(('127.0.0.1', port), timeout=2).close()
        finally:
            client.close()
