from __future__ import annotations

import random
import time
from typing import List, Tuple

from messages import Card


class Suit:
    COEUR = "♥"
    CARREAU = "♦"
    TREFLE = "♣"
    PIQUE = "♠"


def new_deck() -> List[Card]:
    suits = [Suit.COEUR, Suit.CARREAU, Suit.TREFLE, Suit.PIQUE]
    deck: List[Card] = []
    for s in suits:
        for v in range(2, 15):
            deck.append(Card(value=v, suit=s))
    rng = random.Random(time.time_ns())
    rng.shuffle(deck)
    return deck


def deal_hands(deck: List[Card]) -> Tuple[List[Card], List[Card]]:
    half = len(deck) // 2
    return deck[:half].copy(), deck[half:].copy()


class Game:
    def __init__(self, name: str, hand: List[Card], is_host: bool) -> None:
        self.player_name = name
        self.my_hand = hand
        self.won_cards: List[Card] = []
        self.is_host = is_host

    def draw_card(self) -> Tuple[Card, bool]:
        if not self.my_hand:
            if not self.won_cards:
                return Card(0, "?"), False
            rng = random.Random(time.time_ns())
            rng.shuffle(self.won_cards)
            self.my_hand = self.won_cards
            self.won_cards = []
        card = self.my_hand.pop(0)
        return card, True

    def draw_cards(self, n: int) -> Tuple[List[Card], bool]:
        cards: List[Card] = []
        for _ in range(n):
            c, ok = self.draw_card()
            if not ok:
                return cards, False
            cards.append(c)
        return cards, True

    def win_cards(self, cards: List[Card]) -> None:
        self.won_cards.extend(cards)

    def total_cards(self) -> int:
        return len(self.my_hand) + len(self.won_cards)

    def has_cards(self) -> bool:
        return self.total_cards() > 0


def compare_cards(c1: Card, c2: Card) -> int:
    if c1.value > c2.value:
        return 1
    if c1.value < c2.value:
        return -1
    return 0
