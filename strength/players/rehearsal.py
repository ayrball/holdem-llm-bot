"""Two simple scripts for rehearsals. They test the test, and never count for a pass."""


class Script:
    def start(self, seed, params):
        self.hands = 0
        return {}

    def finish(self, seat, number, history):
        self.hands += 1
        return self.hands


class Folder(Script):
    """Checks when it is free. Folds to every bet."""

    def act(self, s, u):
        return ("fold" if s["can_fold"] else "passive"), None, "script"


class MinBettor(Script):
    """Makes the smallest bet or raise three times out of ten. Calls otherwise."""

    def act(self, s, u):
        if s["min_to"] is not None and u < .3:
            return "raise", s["min_to"], "script"
        return "passive", None, "script"
