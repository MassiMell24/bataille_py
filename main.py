from __future__ import annotations

import argparse
import json
import os
import queue
import socket
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

if __package__ is None or __package__ == "":
    sys.path.append(os.path.dirname(__file__))

try:
    from .game import Game, compare_cards, deal_hands, new_deck
    from .messages import Card, Message, MsgType
    from .network import Discovery, connect_with_timeout, create_server_socket, new_peer_id, PeerInfo
except ImportError:
    from game import Game, compare_cards, deal_hands, new_deck
    from messages import Card, Message, MsgType
    from network import Discovery, connect_with_timeout, create_server_socket, new_peer_id, PeerInfo


game_lock = threading.Lock()
ready_lock = threading.Lock()


game: Optional[Game] = None
pot: List[Card] = []


class OpponentPlays:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._plays: Dict[Tuple[int, int], Dict[str, object]] = {}

    def store(self, turn: int, step: int, card: Card, hidden: Optional[List[Card]] = None, is_bataille: bool = False) -> None:
        with self._cond:
            self._plays[(turn, step)] = {
                "card": card,
                "hidden": hidden or [],
                "is_bataille": is_bataille,
            }
            self._cond.notify_all()

    def wait(self, turn: int, step: int) -> Dict[str, object]:
        with self._cond:
            while (turn, step) not in self._plays:
                self._cond.wait()
            return self._plays.pop((turn, step))


class ReadyState:
    def __init__(self) -> None:
        self.my_ready = False
        self.opponent_ready = False
        self._cond = threading.Condition(ready_lock)

    def set_my_ready(self) -> None:
        with self._cond:
            self.my_ready = True
            self._cond.notify_all()

    def set_opponent_ready(self) -> None:
        with self._cond:
            self.opponent_ready = True
            self._cond.notify_all()

    def wait_both(self) -> None:
        with self._cond:
            while not (self.my_ready and self.opponent_ready):
                self._cond.wait()


def send_msg(sock_writer, msg: Message) -> None:
    payload = json.dumps(msg.to_json(), ensure_ascii=False)
    sock_writer.write(payload + "\n")
    sock_writer.flush()


def receive_loop(sock_reader, sock_writer, my_name: str, opp_plays: OpponentPlays, ready_state: ReadyState) -> None:
    global game, pot
    while True:
        line = sock_reader.readline()
        if not line:
            print("❌ Connexion perdue avec l'adversaire.")
            sys.exit(1)
        line = line.strip()
        if not line:
            continue
        try:
            msg = Message.from_json(json.loads(line))
        except Exception:
            continue

        if msg.type == MsgType.HELLO:
            print(f"👋 Adversaire: {msg.peer_name}")
        elif msg.type == MsgType.DEAL:
            with game_lock:
                game = Game(my_name, msg.cards or [], False)
            print(f"🃏 Cartes reçues: {len(msg.cards or [])} cartes")
            send_msg(sock_writer, Message(type=MsgType.READY))
            ready_state.set_my_ready()
        elif msg.type == MsgType.READY:
            ready_state.set_opponent_ready()
        elif msg.type == MsgType.PLAY and msg.card is not None:
            opp_plays.store(msg.turn or 0, msg.step or 0, msg.card)
        elif msg.type == MsgType.BATAILLE and msg.card is not None:
            opp_plays.store(msg.turn or 0, msg.step or 0, msg.card, msg.cards or [], True)
        elif msg.type == MsgType.CHAT:
            print(f"\n💬 {msg.peer_name}: {msg.text}")
        elif msg.type == MsgType.GAME_OVER:
            print(f"\n🏆 PARTIE TERMINÉE ! Gagnant: {msg.winner}")
            sys.exit(0)


def game_loop(sock_writer, my_name: str, opp_plays: OpponentPlays, ready_state: ReadyState) -> None:
    global game, pot
    round_num = 1
    while True:
        with game_lock:
            if not game or not game.has_cards():
                print("\n😢 Tu n'as plus de cartes. Tu as perdu !")
                send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire"))
                time.sleep(1)
                sys.exit(0)
            total = game.total_cards()

        print(f"\n--- Tour {round_num} --- (Tes cartes: {total})")
        try:
            user_input = input("Appuie sur [Entrée] pour jouer ta carte (ou tape 'q' pour quitter) > ")
        except KeyboardInterrupt:
            print("\n👋 Tu quittes la partie.")
            send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire (abandon)"))
            sys.exit(0)
        if user_input.strip().lower() in {"q", "quit"}:
            print("👋 Tu quittes la partie.")
            send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire (abandon)"))
            sys.exit(0)

        with game_lock:
            card, ok = game.draw_card() if game else (Card(0, "?"), False)
        if not ok:
            print("😢 Plus de cartes !")
            send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire"))
            sys.exit(0)

        print(f"🃏 Tu joues: {card}")
        send_msg(sock_writer, Message(type=MsgType.PLAY, card=card, turn=round_num, step=0))
        pot.append(card)

        print("⏳ En attente de la carte adverse...", end="")
        opp_play = opp_plays.wait(round_num, 0)
        opp_card = opp_play["card"]
        print(f"\n🃏 Adversaire joue: {opp_card}")
        pot.append(opp_card)

        result = compare_cards(card, opp_card)
        if result > 0:
            print(f"✅ Tu gagnes ce tour ! (+{len(pot)} cartes)")
            with game_lock:
                game.win_cards(pot)
            pot = []
        elif result < 0:
            print(f"❌ Tu perds ce tour ! (-{len(pot)} cartes)")
            pot = []
        else:
            print("⚔️  BATAILLE !")
            do_bataille(sock_writer, my_name, opp_plays, round_num, 1)

        round_num += 1


def do_bataille(sock_writer, my_name: str, opp_plays: OpponentPlays, turn: int, step: int) -> None:
    global game, pot
    print("On pose 1 carte face cachée + 1 carte face visible...")

    with game_lock:
        hidden_cards, ok = game.draw_cards(1) if game else ([], False)
        if not ok:
            print("😢 Plus assez de cartes pour la bataille !")
            send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire"))
            sys.exit(0)
        visible_card, ok2 = game.draw_card() if game else (Card(0, "?"), False)
        if not ok2:
            print("😢 Plus assez de cartes pour la bataille !")
            send_msg(sock_writer, Message(type=MsgType.GAME_OVER, winner="Adversaire"))
            sys.exit(0)

    print("🔒 Carte cachée: [???]")
    print(f"🃏 Carte visible: {visible_card}")

    pot.extend(hidden_cards)
    pot.append(visible_card)

    send_msg(
        sock_writer,
        Message(type=MsgType.BATAILLE, card=visible_card, cards=hidden_cards, turn=turn, step=step),
    )

    print("⏳ En attente de la bataille adverse...", end="")
    opp_play = opp_plays.wait(turn, step)
    if opp_play.get("is_bataille") and opp_play.get("hidden"):
        pot.extend(opp_play["hidden"])  # type: ignore[arg-type]
    opp_card = opp_play["card"]

    print(f"\n🃏 Adversaire (bataille): {opp_card}")
    pot.append(opp_card)

    result = compare_cards(visible_card, opp_card)
    if result > 0:
        print(f"✅ Tu gagnes la bataille ! (+{len(pot)} cartes)")
        with game_lock:
            game.win_cards(pot)
        pot = []
    elif result < 0:
        print(f"❌ Tu perds la bataille ! (-{len(pot)} cartes)")
        pot = []
    else:
        print("⚔️  DOUBLE BATAILLE !")
        do_bataille(sock_writer, my_name, opp_plays, turn, step + 1)


def accept_loop(server_sock: socket.socket, on_conn) -> None:
    while True:
        conn, _ = server_sock.accept()
        on_conn(conn)
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="La bataille P2P (Python)")
    parser.add_argument("--name", default="Joueur", help="Ton nom de joueur")
    parser.add_argument("--port", type=int, default=0, help="Port d'écoute (0 = aléatoire)")
    args = parser.parse_args()

    peer_id = new_peer_id()

    server_sock, tcp_port = create_server_socket(args.port)
    print("===========================================")
    print("   ⚔️  LA BATAILLE - P2P Python ⚔️")
    print("===========================================")
    print(f"Joueur: {args.name}")
    print(f"Peer ID: {peer_id}")
    print(f"Port TCP: {tcp_port}")
    print("En attente d'un adversaire sur le réseau local...")

    connected = threading.Event()
    conn_lock = threading.Lock()
    conn_holder: Dict[str, object] = {}
    is_host = {"value": False}

    def on_connection(sock: socket.socket, host_side: bool) -> None:
        with conn_lock:
            if "sock" in conn_holder:
                try:
                    sock.close()
                except OSError:
                    pass
                return
            conn_holder["sock"] = sock
            is_host["value"] = host_side
            connected.set()

    threading.Thread(target=accept_loop, args=(server_sock, lambda s: on_connection(s, False)), daemon=True).start()

    discovery = Discovery(peer_id, args.name, tcp_port)
    discovery.start()
    peer_queue: "queue.Queue[PeerInfo]" = discovery.queue()

    def connect_loop() -> None:
        while not connected.is_set():
            try:
                peer = peer_queue.get(timeout=1.0)
            except queue.Empty:
                continue
            if peer.peer_id == peer_id:
                continue
            if peer.peer_id > peer_id:
                continue
            sock = connect_with_timeout(peer.host, peer.port)
            if sock is None:
                continue
            on_connection(sock, True)
            return

    threading.Thread(target=connect_loop, daemon=True).start()

    connected.wait()
    discovery.stop()

    sock = conn_holder["sock"]  # type: ignore[assignment]
    sock_reader = sock.makefile("r", encoding="utf-8", newline="\n")
    sock_writer = sock.makefile("w", encoding="utf-8", newline="\n")

    send_msg(sock_writer, Message(type=MsgType.HELLO, peer_name=args.name))

    opp_plays = OpponentPlays()
    ready_state = ReadyState()

    threading.Thread(target=receive_loop, args=(sock_reader, sock_writer, args.name, opp_plays, ready_state), daemon=True).start()

    time.sleep(1)

    if is_host["value"]:
        print("\n🃏 Distribution des cartes...")
        deck = new_deck()
        hand1, hand2 = deal_hands(deck)
        with game_lock:
            global game
            game = Game(args.name, hand1, True)
        send_msg(sock_writer, Message(type=MsgType.DEAL, cards=hand2))
        send_msg(sock_writer, Message(type=MsgType.READY))
        ready_state.set_my_ready()
        print(f"Tu as {game.total_cards()} cartes.")
        time.sleep(0.5)
    else:
        print("⏳ En attente de la distribution...")
        while True:
            with game_lock:
                if game is not None:
                    break
            time.sleep(0.1)
        print(f"Tu as {game.total_cards()} cartes.")

    ready_state.wait_both()
    game_loop(sock_writer, args.name, opp_plays, ready_state)


if __name__ == "__main__":
    main()
