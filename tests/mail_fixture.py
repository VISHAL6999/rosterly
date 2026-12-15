"""In-memory transport; injected only with Flask TESTING=True. Never a runtime mode."""


class TestMailer:
    ready = True

    def __init__(self):
        self.messages = []

    def require_ready(self):
        pass

    def send_verification(self, recipient, token):
        self.messages.append((recipient, token))
