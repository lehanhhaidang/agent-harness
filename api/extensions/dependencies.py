"""FastAPI dependencies that hand the composition root's services to handlers."""

from typing import Annotated

from fastapi import Depends, Request

from extensions.application_services import ApplicationServices


def get_application_services(request: Request) -> ApplicationServices:
    """Return the services built at startup. Fails loudly if the app was not built by `create_app`."""
    services = request.app.state.services
    if not isinstance(services, ApplicationServices):
        raise TypeError("application services are missing; build the app with create_app()")
    return services


ServicesDep = Annotated[ApplicationServices, Depends(get_application_services)]
