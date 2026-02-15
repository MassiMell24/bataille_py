from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional


class MsgType:
    HELLO = "hello"
    READY = "ready"
    DEAL = "deal"
    PLAY = "play"
    RESULT = "result"
    GAME_OVER = "game_over"
    CHAT = "chat"
    BATAILLE = "bataille"


@dataclass
class Card:
    value: int
    suit: str

    def __str__(self) -> str:
        name_map = {11: "Valet", 12: "Dame", 13: "Roi", 14: "As"}
        name = name_map.get(self.value, str(self.value))
        return f"{name}{self.suit}"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Card":
        return Card(value=int(data["value"]), suit=str(data["suit"]))


@dataclass
class Message:
    type: str
    peer_name: Optional[str] = None
    card: Optional[Card] = None
    cards: Optional[List[Card]] = None
    text: Optional[str] = None
    winner: Optional[str] = None
    score: Optional[int] = None
    turn: Optional[int] = None
    step: Optional[int] = None

    def to_json(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "type": self.type,
            "peer_name": self.peer_name,
            "text": self.text,
            "winner": self.winner,
            "score": self.score,
            "turn": self.turn,
            "step": self.step,
        }
        if self.card is not None:
            payload["card"] = self.card.to_dict()
        if self.cards is not None:
            payload["cards"] = [c.to_dict() for c in self.cards]
        return {k: v for k, v in payload.items() if v is not None}

    @staticmethod
    def from_json(data: Dict[str, Any]) -> "Message":
        card = Card.from_dict(data["card"]) if "card" in data else None
        cards = [Card.from_dict(c) for c in data.get("cards", [])] if "cards" in data else None
        return Message(
            type=str(data.get("type", "")),
            peer_name=data.get("peer_name"),
            card=card,
            cards=cards,
            text=data.get("text"),
            winner=data.get("winner"),
            score=data.get("score"),
            turn=data.get("turn"),
            step=data.get("step"),
        )
