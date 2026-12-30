"""Send notifications to the Apprise URLs set by the users.

Any user can set these URLs, so they can't be trusted: the server must not be
used to reach hosts of its own network, such as Redis, nor to read its files.
"""

import ipaddress
import logging
import re
import socket
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import apprise
from apprise.attachment.file import AttachFile
from django.conf import settings

logger = logging.getLogger(__name__)

# https://www.rfc-editor.org/rfc/rfc9110#name-tokens
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")

CONNECT_EVENTS = {"socket.connect", "socket.sendto", "socket.sendmsg"}


@dataclass
class ConnectionGuard:
    """Destinations allowed and blocked while sending a notification."""

    allowed_networks: list
    blocked: list = field(default_factory=list)

    def allows(self, host):
        """Return whether an address is public or allowed by the admin."""
        try:
            # IPv6 addresses can have a scope, like fe80::1%eth0
            ip = ipaddress.ip_address(host.split("%")[0])
        except ValueError:
            # Not resolved yet, so there is no way to know where it leads
            return False

        ip = getattr(ip, "ipv4_mapped", None) or ip
        if any(ip in network for network in self.allowed_networks):
            return True
        return ip.is_global and not ip.is_multicast


_guard = ContextVar("notification_connection_guard", default=None)


def _check_connection(event, args):
    """Block the connections to hosts that aren't allowed.

    This is checked when connecting and not when the URL is saved because the
    destination can change afterwards, through a redirect or the DNS records.
    """
    if event not in CONNECT_EVENTS:
        return

    guard = _guard.get()
    if guard is None:
        return

    address = args[1]
    # Unix sockets have a path instead of a host and port, which is never allowed
    host = address[0] if isinstance(address, tuple) else str(address)
    if not guard.allows(host):
        guard.blocked.append(host)
        msg = f"Notifications can't be sent to {host}"
        raise PermissionError(msg)


sys.addaudithook(_check_connection)


def _get_allowed_networks():
    """Return the networks of the hosts allowed by the admin."""
    networks = []
    for host in settings.NOTIFICATION_ALLOWED_HOSTS:
        try:
            networks.append(ipaddress.ip_network(host, strict=False))
        except ValueError:
            try:
                addresses = socket.getaddrinfo(host, None)
            except OSError:
                logger.warning("Could not resolve allowed notification host %s", host)
                continue
            networks.extend(
                ipaddress.ip_network(address[4][0].split("%")[0])
                for address in addresses
            )
    return networks


@contextmanager
def guard_connections():
    """Only allow connections to public hosts and the ones set by the admin."""
    guard = ConnectionGuard(_get_allowed_networks())
    token = _guard.set(guard)
    try:
        yield guard
    finally:
        _guard.reset(token)


def _is_safe_service(service):
    """Return whether a service has valid headers and doesn't read local files."""
    # Options like the template of the message can be the path of a file or a URL
    attachments = [
        attachment
        for value in vars(service).values()
        if isinstance(value, apprise.AppriseAttachment)
        for attachment in value
    ]
    if any(isinstance(attachment, AttachFile) for attachment in attachments):
        return False

    # Other characters can be used to send commands to services that aren't HTTP
    return all(
        HEADER_NAME.fullmatch(name)
        for source in (service, *attachments)
        for name in getattr(source, "headers", None) or {}
    )


def is_valid_url(url):
    """Return whether a URL is a valid and safe Apprise URL."""
    apobj = apprise.Apprise()
    return bool(apobj.add(url)) and all(_is_safe_service(service) for service in apobj)


def notify(urls, title, body):
    """Send a notification to the URLs.

    Returns:
        Tuple with whether it was sent to all of them and the blocked hosts
    """
    # The guard only covers the current thread, so don't send them in parallel
    apobj = apprise.Apprise(asset=apprise.AppriseAsset(async_mode=False))

    all_valid = True
    for url in urls:
        # The URLs could have been saved before they were validated
        if is_valid_url(url):
            apobj.add(url)
        else:
            all_valid = False
            logger.warning("Skipping invalid notification URL")

    with guard_connections() as guard:
        sent = apobj.notify(title=title, body=body)

    if guard.blocked:
        logger.warning(
            "Blocked notification to %s, add it to NOTIFICATION_ALLOWED_HOSTS "
            "to allow it",
            ", ".join(guard.blocked),
        )
    return bool(sent) and all_valid, guard.blocked
