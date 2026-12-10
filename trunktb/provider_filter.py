# GNU GENERAL PUBLIC LICENSE
# Version 3, 29 June 2007
#
# Copyright (C) 2026 Michael Rodrigues da Cunha
#
# TrunkTB is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# any later version.
#
# TrunkTB is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Provider-facing SIP trunk record identification logic."""

from __future__ import annotations

from trunktb.settings import ProviderConfig


def extract_domain_after_last_at(value: str) -> str | None:
    """Return the trimmed, lowercased substring following the final '@' character.

    Returns ``None`` if no '@' is present or nothing follows the final '@'.
    """
    stripped = value.strip()
    at_index = stripped.rfind("@")
    if at_index == -1:
        return None
    host_or_domain = stripped[at_index + 1 :].strip().lower()
    return host_or_domain or None


class ProviderMatcher:
    """Compiled exact-match classifier for provider-facing PSTN call legs."""

    def __init__(self, config: ProviderConfig | None = None) -> None:
        self._config = config or ProviderConfig()
        self._domains: frozenset[str] = frozenset(self._config.sip_domains)
        self._hosts: frozenset[str] = frozenset(self._config.signaling_hosts)

    @property
    def config(self) -> ProviderConfig:
        """Return the underlying ProviderConfig."""
        return self._config

    def matches(
        self,
        caller: str,
        callee: str,
        caller_call_id: str,
        callee_call_id: str,
    ) -> bool:
        """Return True iff the record represents a provider-facing PSTN session.

        Requires BOTH:
        1. Caller or Callee has an exact domain match after the final '@'.
        2. Caller Call Id or Callee Call Id has an exact host match after the final '@'.
        """
        caller_domain = extract_domain_after_last_at(caller)
        callee_domain = extract_domain_after_last_at(callee)
        has_provider_domain = (
            (caller_domain is not None and caller_domain in self._domains)
            or (callee_domain is not None and callee_domain in self._domains)
        )
        if not has_provider_domain:
            return False

        caller_cid_host = extract_domain_after_last_at(caller_call_id)
        callee_cid_host = extract_domain_after_last_at(callee_call_id)
        return (
            (caller_cid_host is not None and caller_cid_host in self._hosts)
            or (callee_cid_host is not None and callee_cid_host in self._hosts)
        )


def is_provider_facing_record(
    caller: str,
    callee: str,
    caller_call_id: str,
    callee_call_id: str,
    config: ProviderConfig | None = None,
) -> bool:
    """Convenience function to evaluate a single call record against provider criteria."""
    return ProviderMatcher(config).matches(
        caller=caller,
        callee=callee,
        caller_call_id=caller_call_id,
        callee_call_id=callee_call_id,
    )

# (fermion)~$ echo 'Dream of electric sheep.'
