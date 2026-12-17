"""Register a VLE so this tool will accept launches from it.

    # Moodle: the three endpoint URLs are derived from the site URL
    uv run python -m app.register_platform \\
        --issuer https://moodle.example.org \\
        --client-id AbCdEf123 \\
        --deployment-id 1

    # Anything else: give the URLs its own registration page showed you
    uv run python -m app.register_platform \\
        --issuer https://canvas.example.org \\
        --client-id 10000000000001 \\
        --deployment-id 1:abcdef \\
        --auth-login-url https://canvas.example.org/api/lti/authorize_redirect \\
        --auth-token-url https://canvas.example.org/login/oauth2/token \\
        --jwks-url https://canvas.example.org/api/lti/security/jwks

    uv run python -m app.register_platform --list
    uv run python -m app.register_platform --remove --issuer ... --client-id ...

Re-running a registration updates it rather than duplicating it, so this is also how to fix
a platform whose URLs have changed.
"""

import argparse
import sys

from app.db import SessionLocal
from app.lti.registration import (
    Registration,
    RegistrationError,
    list_registrations,
    register_platform,
    remove_platform,
)


def _describe(registration: Registration) -> str:
    """Format one registration for the terminal.

    Args:
        registration: What to print.

    Returns:
        A short indented block.
    """
    deployments = ", ".join(registration.deployment_ids) or "(none - no launch will be accepted)"
    return "\n".join(
        [
            f"  issuer         {registration.issuer}",
            f"  client_id      {registration.client_id}",
            f"  deployments    {deployments}",
            f"  auth login     {registration.auth_login_url}",
            f"  auth token     {registration.auth_token_url}",
            f"  jwks           {registration.jwks_url}",
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    """The command's arguments.

    Returns:
        The parser, exposed separately so the tests can exercise it.
    """
    parser = argparse.ArgumentParser(
        prog="python -m app.register_platform",
        description="Register a VLE as an LTI 1.3 platform this tool accepts launches from.",
    )
    parser.add_argument("--issuer", help="The platform's issuer, e.g. https://moodle.example.org")
    parser.add_argument("--client-id", help="The client id the platform assigned this tool")
    parser.add_argument(
        "--deployment-id",
        action="append",
        default=[],
        dest="deployment_ids",
        help="A deployment id to accept. Repeat for several.",
    )
    parser.add_argument("--auth-login-url", help="Default: the Moodle path under --issuer")
    parser.add_argument("--auth-token-url", help="Default: the Moodle path under --issuer")
    parser.add_argument("--jwks-url", help="Default: the Moodle path under --issuer")
    parser.add_argument("--list", action="store_true", help="Show every registration and exit")
    parser.add_argument("--remove", action="store_true", help="Delete the named registration")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command.

    Args:
        argv: Arguments, defaulting to the real command line.

    Returns:
        A process exit status: 0 on success, 2 on a usage or registration error.
    """
    args = build_parser().parse_args(argv)

    with SessionLocal() as session:
        if args.list:
            registrations = list_registrations(session)
            if not registrations:
                print("No platforms are registered. No launch will be accepted.")
                return 0
            print(f"{len(registrations)} platform(s) registered:\n")
            for registration in registrations:
                print(_describe(registration), end="\n\n")
            return 0

        if not args.issuer or not args.client_id:
            print("--issuer and --client-id are required.", file=sys.stderr)
            return 2

        if args.remove:
            if remove_platform(session, args.issuer, args.client_id):
                print(f"Removed {args.issuer} / {args.client_id}.")
                return 0
            print("Nothing to remove: no such registration.", file=sys.stderr)
            return 2

        try:
            registration = register_platform(
                session,
                issuer=args.issuer,
                client_id=args.client_id,
                deployment_ids=args.deployment_ids,
                auth_login_url=args.auth_login_url,
                auth_token_url=args.auth_token_url,
                jwks_url=args.jwks_url,
            )
        except RegistrationError as exc:
            print(str(exc), file=sys.stderr)
            return 2

    print("Registered." if registration.created else "Updated the existing registration.")
    print(_describe(registration))
    if not registration.deployment_ids:
        print(
            "\nNo deployment id yet. Moodle shows one on the tool's registration page; "
            "re-run with --deployment-id to add it, or launches will be refused.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
