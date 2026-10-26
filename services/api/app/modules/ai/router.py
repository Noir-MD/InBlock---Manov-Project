"""Local-agent route names for the AI module.

The Windows desktop agent uses ``http.server`` rather than FastAPI, so
``apps/desktop-agent/inblock_agent/server/app.py`` binds these paths to its
authenticated request handler.
"""

AI_SETTINGS_PATH = "/api/ai/settings"
AI_TEST_PATH = "/api/ai/test"
AI_QUIZ_PATH = "/api/ai/quiz"

AI_GET_ROUTES = frozenset({AI_SETTINGS_PATH})
AI_POST_ROUTES = frozenset({AI_SETTINGS_PATH, AI_TEST_PATH, AI_QUIZ_PATH})
