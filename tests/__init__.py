from contextlib import contextmanager
from pathlib import Path

import wsgiadapter
from flask import template_rendered

import warehouse14

PROJECT_BASE_PATH = Path(warehouse14.__file__).parent.parent


class WSGIAdapter(wsgiadapter.WSGIAdapter):
    """
    requests-wsgi-adapter passes CONTENT_LENGTH as int, WSGI (and Werkzeug) requires a str
    """

    def __init__(self, app):
        def wsgi_app(environ, start_response):
            environ["CONTENT_LENGTH"] = str(environ["CONTENT_LENGTH"])
            return app(environ, start_response)

        super().__init__(wsgi_app)


@contextmanager
def captured_templates(app):
    recorded = []

    def record(sender, template, context, **extra):
        recorded.append((template, context))

    template_rendered.connect(record, app)
    try:
        yield recorded
    finally:
        template_rendered.disconnect(record, app)
