from rest_framework.negotiation import DefaultContentNegotiation


class FileContentNegotiation(DefaultContentNegotiation):
    def select_renderer(
        self, request, renderers, format_suffix=None
    ):
        return renderers[0], renderers[0].media_type