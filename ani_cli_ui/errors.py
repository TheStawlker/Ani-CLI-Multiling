"""Erreurs utilisateur affichables dans l'interface."""


class UiError(Exception):
    """Erreur claire destinée à l'utilisateur (toast / JSON)."""

    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details

    def as_dict(self):
        payload = {"ok": False, "error": self.message}
        if self.details is not None:
            payload["details"] = self.details
        return payload
