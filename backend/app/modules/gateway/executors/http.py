import ipaddress
import os
import socket
from typing import Any, Dict, List, Optional
import urllib.parse
import httpx

from backend.app.modules.gateway.executors.base import BaseToolExecutor


class SSRFBlockedException(Exception):
    """Raised when an HTTP request targets a blocked host, loopback, or private IP."""
    pass


class HTTPToolExecutor(BaseToolExecutor):
    """Safe HTTP executor with host allowlist, resolve-then-pin IP, and SSRF defenses."""

    def __init__(self):
        pass

    @staticmethod
    def _is_ip_allowed(ip_str: str, allow_private: bool = False) -> bool:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False

        if allow_private:
            return True

        if ip.is_loopback:
            return False
        if ip.is_link_local:
            return False
        if ip.is_private:
            return False
        if ip.is_multicast:
            return False
        if ip.is_reserved:
            return False
        if ip.is_unspecified:
            return False
        return True

    def _resolve_and_validate_host(
        self,
        hostname: str,
        port: int,
        allow_private: bool = False,
    ) -> str:
        # Check if hostname itself is directly an IP literal
        try:
            ip_obj = ipaddress.ip_address(hostname)
            ip_str = str(ip_obj)
            if not self._is_ip_allowed(ip_str, allow_private):
                raise SSRFBlockedException(
                    f"SSRF blocked: IP '{ip_str}' is in a prohibited range (loopback, private, link-local)"
                )
            return ip_str
        except ValueError:
            pass

        # DNS resolution
        try:
            addr_info = socket.getaddrinfo(
                hostname, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
            )
        except socket.gaierror as e:
            raise SSRFBlockedException(f"Failed to resolve host '{hostname}': {e}")

        if not addr_info:
            raise SSRFBlockedException(f"No IP addresses resolved for host '{hostname}'")

        # Check all resolved IPs; block if any IP is restricted
        allowed_ips: List[str] = []
        for family, socktype, proto, canonname, sockaddr in addr_info:
            ip_str = sockaddr[0]
            if not self._is_ip_allowed(ip_str, allow_private):
                raise SSRFBlockedException(
                    f"SSRF blocked: Host '{hostname}' resolved to prohibited IP '{ip_str}'"
                )
            allowed_ips.append(ip_str)

        return allowed_ips[0]

    def _check_host_allowlist(self, hostname: str, allowlist: List[str]) -> None:
        if not allowlist:
            # If an allowlist is not provided, enforce that arbitrary hosts cannot be contacted
            raise SSRFBlockedException("No host_allowlist configured for HTTP tool")

        hostname_lower = hostname.lower()
        for allowed in allowlist:
            allowed_lower = allowed.lower()
            if allowed_lower.startswith("*."):
                domain_suffix = allowed_lower[2:]
                if hostname_lower.endswith(domain_suffix) or hostname_lower == domain_suffix:
                    return
            elif hostname_lower == allowed_lower:
                return

        raise SSRFBlockedException(
            f"Host '{hostname}' is not in the configured host_allowlist: {allowlist}"
        )

    async def execute(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        config: Dict[str, Any],
        session_id: str,
        seed: int = 42,
    ) -> Any:
        raw_url = config.get("url") or arguments.get("url")
        if not raw_url:
            raise ValueError("HTTP tool configuration or arguments must specify a 'url'")

        # Interpolate arguments into URL if template syntax used
        try:
            url = raw_url.format(**arguments)
        except Exception:
            url = raw_url

        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise SSRFBlockedException(f"Unsupported URL scheme '{parsed.scheme}', must be http or https")

        hostname = parsed.hostname
        if not hostname:
            raise SSRFBlockedException("Invalid URL: missing hostname")

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        allow_private = config.get("allow_private_ips", False)
        host_allowlist = config.get("host_allowlist", [])

        # 1. Host allowlist check
        self._check_host_allowlist(hostname, host_allowlist)

        # 2. Resolve-then-pin IP check
        pinned_ip = self._resolve_and_validate_host(hostname, port, allow_private=allow_private)

        # 3. Server-side secret injection
        headers = dict(config.get("headers", {}))
        secrets_map = config.get("secrets_map", {})
        for header_name, env_var in secrets_map.items():
            secret_val = os.environ.get(env_var)
            if secret_val:
                headers[header_name] = secret_val

        # Preserve Host header for virtual hosting
        headers["Host"] = hostname

        # 4. Construct request to pinned IP
        method = (config.get("method") or arguments.get("method") or "GET").upper()
        timeout = float(config.get("timeout_seconds", 10.0))
        max_bytes = int(config.get("output_size_cap", 1048576))  # 1 MB

        # Format IPv6 addresses with brackets if needed
        host_repr = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
        pinned_url = urllib.parse.urlunparse((
            parsed.scheme,
            f"{host_repr}:{port}",
            parsed.path or "/",
            parsed.params,
            parsed.query,
            "",
        ))

        body = arguments.get("body") if method in ("POST", "PUT", "PATCH") else None
        params = arguments.get("params") if method == "GET" else None

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            verify=False if parsed.scheme == "https" else True,
        ) as client:
            resp = await client.request(
                method=method,
                url=pinned_url,
                headers=headers,
                params=params,
                json=body if isinstance(body, dict) else None,
                content=body.encode("utf-8") if isinstance(body, str) else None,
            )

            # Check if redirect
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location")
                if location:
                    # Validate redirect target
                    redir_parsed = urllib.parse.urlparse(location)
                    redir_host = redir_parsed.hostname or hostname
                    self._check_host_allowlist(redir_host, host_allowlist)
                    self._resolve_and_validate_host(
                        redir_host,
                        redir_parsed.port or (443 if redir_parsed.scheme == "https" else 80),
                        allow_private=allow_private,
                    )

            content_bytes = resp.content
            if len(content_bytes) > max_bytes:
                content_bytes = content_bytes[:max_bytes]

            try:
                parsed_body = resp.json()
            except Exception:
                parsed_body = content_bytes.decode("utf-8", errors="replace")

            return {
                "status_code": resp.status_code,
                "data": parsed_body,
                "pinned_ip": pinned_ip,
            }
