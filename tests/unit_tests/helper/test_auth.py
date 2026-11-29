from unittest.mock import Mock, patch

from fastapi import Depends, FastAPI

from superagi.helper.auth import get_current_user, get_user_organisation


def test_auth_helpers_are_valid_fastapi_dependencies():
    # FastAPI analyzes a route's dependency tree when the route is registered and raises on
    # invalid parameters (e.g. `request: Request = Depends()` fails with "Cannot specify
    # `Depends` for type Request"). Registering a route that uses both helpers must succeed.
    app = FastAPI()

    @app.get("/probe")
    def probe(user=Depends(get_current_user), organisation=Depends(get_user_organisation)):
        return {}

    assert any(getattr(route, "path", None) == "/probe" for route in app.routes)


@patch("superagi.helper.auth.db")
@patch("superagi.helper.auth.get_config", return_value="PROD")
def test_get_current_user_in_prod_uses_jwt_subject(mock_get_config, mock_db):
    authorize = Mock()
    authorize.get_jwt_subject.return_value = "user@example.com"
    expected = mock_db.session.query.return_value.filter.return_value.first.return_value

    assert get_current_user(authorize) is expected
    authorize.get_jwt_subject.assert_called_once_with()


@patch("superagi.helper.auth.db")
@patch("superagi.helper.auth.get_config", return_value="DEV")
def test_get_current_user_in_dev_does_not_read_the_token(mock_get_config, mock_db):
    authorize = Mock()

    get_current_user(authorize)
    authorize.get_jwt_subject.assert_not_called()
