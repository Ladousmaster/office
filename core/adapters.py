from allauth.account.adapter import DefaultAccountAdapter


class BezRegistraceAdapter(DefaultAccountAdapter):
    """Interní aplikace: účty zakládá jen správce, veřejná registrace je vypnutá."""

    def is_open_for_signup(self, request):
        return False
