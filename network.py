from __future__ import annotations

import json
import queue
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Optional, Tuple


DISCOVERY_PORT = 9999
DISCOVERY_INTERVAL = 1.0


@dataclass
class PeerInfo:
    peer_id: str
    name: str
    host: str
    port: int


class Discovery:
    def __init__(self, peer_id: str, name: str, tcp_port: int) -> None:
        self.peer_id = peer_id
        self.name = name
        self.tcp_port = tcp_port
        self._stop = threading.Event()
        self._q: "queue.Queue[PeerInfo]" = queue.Queue()
        self._listen_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._broadcast_thread = threading.Thread(target=self._broadcast_loop, daemon=True)

    def start(self) -> None:
        self._listen_thread.start()
        self._broadcast_thread.start()

    def stop(self) -> None:
        self._stop.set()

    def queue(self) -> "queue.Queue[PeerInfo]":
        return self._q

    def _broadcast_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        payload = json.dumps(
            {
                "peer_id": self.peer_id,
                "name": self.name,
                "port": self.tcp_port,
            }
        ).encode("utf-8")
        while not self._stop.is_set():
            try:
                sock.sendto(payload, ("255.255.255.255", DISCOVERY_PORT))
            except OSError:
                pass
            time.sleep(DISCOVERY_INTERVAL)

    def _listen_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", DISCOVERY_PORT))
        except OSError:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
                msg = json.loads(data.decode("utf-8"))
                peer_id = str(msg.get("peer_id", ""))
                if not peer_id or peer_id == self.peer_id:
                    continue
                port = int(msg.get("port", 0))
                name = str(msg.get("name", "Joueur"))
                self._q.put(PeerInfo(peer_id=peer_id, name=name, host=addr[0], port=port))
            except Exception:
                continue


def create_server_socket(port: int) -> Tuple[socket.socket, int]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    sock.listen(1)
    return sock, sock.getsockname()[1]


def connect_with_timeout(host: str, port: int, timeout: float = 2.0) -> Optional[socket.socket]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        sock.settimeout(None)
        return sock
    except OSError:
        sock.close()
        return None


def new_peer_id() -> str:
    return uuid.uuid4().hex
