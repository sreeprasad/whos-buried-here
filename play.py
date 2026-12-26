"""Play in the terminal. Uses three sample companies and no AI, so it costs nothing."""
from pathlib import Path

from buried.deck import Deck
from buried.game import Game, build_game

deck = Deck.load(Path(__file__).parent / "data" / "sample_deck.json")
game = Game(build_game(deck), deck, "terminal")
view = game.start()
print("\nWHO'S BURIED HERE?  Six guesses. Type 'give up' to see the answer.")
while view["status"] not in ("finished", "empty"):
    if view["status"] == "guessing":
        name = " ".join("_" if ch is None else ch for ch in view["letters"])
        print(f"\nLevel {view['level']} ({view['level_name']})   {name}   {view['guesses_left']} guesses left")
        if view["notice"]:
            print(view["notice"])
        print(f"{view['kind']}, {view['years']}")
        print(f'  "{view["clues"][-1]}"')
        text = input("Your guess: ")
        view = game.give_up() if text.strip().lower() == "give up" else game.guess(text)
    else:
        a = view["answer"]
        print(f"\n{'You found it!' if view['status'] == 'won' else 'Too late.'} {a['name']}, {a['started']} to {a['closed']}")
        print(f"Cause of death: {a['cause']}. {a['story']}")
        input("Press Enter to continue ")
        view = game.carry_on()
print("\nYou cleared all three levels!" if view["status"] == "finished"
      else "\nThere are no more companies at this level yet.")
