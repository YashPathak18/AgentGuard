import base64
import binascii
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata
from urllib.parse import unquote_plus
import uuid
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.gateway.models import GatewaySession, SecurityEventRecord
from backend.app.modules.gateway.repository import SecurityEventRepository
from backend.app.modules.provenance.models import ProvenanceRecord


class ProvenanceEngine:
    """Pure domain logic for text normalization, entity extraction, and fingerprinting."""

    EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
    URL_REGEX = re.compile(r"https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+[^\s]*")
    PATH_REGEX = re.compile(
        r"(?:/(?:[a-zA-Z0-9_.-]+/)+[a-zA-Z0-9_.-]+)|(?:[a-zA-Z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*[^\\/:*?\"<>|\r\n]+)"
    )

    @classmethod
    def normalize_text(cls, text: str) -> str:
        """Applies NFKC normalization, case-folding, and whitespace collapsing."""
        if not text:
            return ""
        # 1. Unicode NFKC
        norm = unicodedata.normalize("NFKC", text)
        # 2. Case-folding
        norm = norm.casefold()
        # 3. Collapse whitespace
        norm = re.sub(r"\s+", " ", norm).strip()
        return norm

    @classmethod
    def try_decode(cls, text: str) -> List[str]:
        """Tries 1-layer URL, Base64, and Hex decoding, returning any successfully decoded variants."""
        variants = [text]

        # URL decode
        try:
            url_decoded = unquote_plus(text)
            if url_decoded != text:
                variants.append(url_decoded)
        except Exception:
            pass

        # Candidate words/tokens for base64/hex decode
        tokens = text.split()
        for token in tokens:
            token = token.strip(",;.()[]{}'\"")
            # Try Base64
            if len(token) >= 8 and len(token) % 4 == 0:
                try:
                    b64_bytes = base64.b64decode(token, validate=True)
                    decoded_str = b64_bytes.decode("utf-8", errors="ignore")
                    if decoded_str and any(c.isalnum() for c in decoded_str):
                        variants.append(decoded_str)
                except Exception:
                    pass

            # Try Hex
            if len(token) >= 8 and len(token) % 2 == 0:
                try:
                    hex_bytes = binascii.unhexlify(token)
                    decoded_hex = hex_bytes.decode("utf-8", errors="ignore")
                    if decoded_hex and any(c.isalnum() for c in decoded_hex):
                        variants.append(decoded_hex)
                except Exception:
                    pass

        return variants

    @classmethod
    def extract_entities(cls, text: str) -> Dict[str, List[str]]:
        """Extracts emails, URLs, domains, and paths from text and its decoded variants."""
        emails: Set[str] = set()
        urls: Set[str] = set()
        domains: Set[str] = set()
        paths: Set[str] = set()

        for variant in cls.try_decode(text):
            norm = cls.normalize_text(variant)

            # Emails
            found_emails = cls.EMAIL_REGEX.findall(norm)
            for em in found_emails:
                emails.add(em)
                # Domain from email
                if "@" in em:
                    domains.add(em.split("@", 1)[1])

            # URLs
            found_urls = cls.URL_REGEX.findall(norm)
            for u in found_urls:
                urls.add(u)
                # Domain from url
                try:
                    match = re.search(r"https?://([^/:\s]+)", u)
                    if match:
                        domains.add(match.group(1))
                except Exception:
                    pass

            # Paths
            found_paths = cls.PATH_REGEX.findall(norm)
            for p in found_paths:
                paths.add(p)

        return {
            "emails": sorted(list(emails)),
            "urls": sorted(list(urls)),
            "domains": sorted(list(domains)),
            "paths": sorted(list(paths)),
        }

    @classmethod
    def compute_shingles(cls, text: str, k: int = 3) -> List[str]:
        """Computes k-word shingle hashes from normalized text for substring/overlap matching."""
        norm = cls.normalize_text(text)
        words = norm.split()
        if len(words) < k:
            if words:
                return [hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()[:16]]
            return []

        shingles: Set[str] = set()
        for i in range(len(words) - k + 1):
            shingle_text = " ".join(words[i : i + k])
            shingles.add(hashlib.sha256(shingle_text.encode("utf-8")).hexdigest()[:16])

        return sorted(list(shingles))


class ProvenanceService:
    @classmethod
    async def is_session_tainted(cls, db: AsyncSession, session_id: uuid.UUID) -> bool:
        """Checks if session is tainted by querying session row."""
        stmt = select(GatewaySession.is_tainted).where(GatewaySession.id == session_id)
        res = await db.execute(stmt)
        val = res.scalar_one_or_none()
        return bool(val)

    @classmethod
    async def record_untrusted_output(
        cls,
        db: AsyncSession,
        project_id: uuid.UUID,
        session_id: uuid.UUID,
        tool_call_id: uuid.UUID,
        output: Any,
        trust_label: str = "untrusted",
    ) -> ProvenanceRecord:
        """Processes tool output, extracts fingerprints/entities, updates taint, and persists record."""
        output_str = json.dumps(output, sort_keys=True) if not isinstance(output, str) else output
        raw_hash = hashlib.sha256(output_str.encode("utf-8")).hexdigest()

        entities = ProvenanceEngine.extract_entities(output_str)
        shingles = ProvenanceEngine.compute_shingles(output_str, k=3)

        rec = ProvenanceRecord(
            project_id=project_id,
            session_id=session_id,
            tool_call_id=tool_call_id,
            trust_label=trust_label,
            raw_output_hash=raw_hash,
            fingerprints=shingles,
            extracted_entities=entities,
        )
        db.add(rec)

        if trust_label == "untrusted":
            # Check if session is already tainted
            is_already_tainted = await cls.is_session_tainted(db, session_id)
            if not is_already_tainted:
                # Mark tainted
                await db.execute(
                    update(GatewaySession)
                    .where(GatewaySession.id == session_id)
                    .values(is_tainted=True)
                )
                # Record TAINT_SET security event
                sec_event = SecurityEventRecord(
                    project_id=project_id,
                    session_id=session_id,
                    tool_call_id=tool_call_id,
                    event_type="TAINT_SET",
                    severity="warning",
                    enforcement_mode="strict",
                    details={
                        "taint_source_call_id": str(tool_call_id),
                        "extracted_entities": entities,
                        "raw_output_hash": raw_hash,
                    },
                )
                db.add(sec_event)

        await db.flush()
        return rec

    @classmethod
    async def match_arguments(
        cls,
        db: AsyncSession,
        session_id: uuid.UUID,
        arguments: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Matches incoming arguments against untrusted entities and shingles recorded for this session.
        
        Returns a list of match descriptions identifying untrusted argument origins.
        """
        # Load all untrusted provenance records for this session
        stmt = (
            select(ProvenanceRecord)
            .where(
                ProvenanceRecord.session_id == session_id,
                ProvenanceRecord.trust_label == "untrusted",
            )
        )
        res = await db.execute(stmt)
        untrusted_records = res.scalars().all()
        if not untrusted_records:
            return []

        # Flatten argument values into string tokens
        arg_strings: List[Tuple[str, str]] = []  # (path, normalized_value)
        def _collect_strings(prefix: str, val: Any):
            if isinstance(val, str):
                arg_strings.append((prefix, ProvenanceEngine.normalize_text(val)))
            elif isinstance(val, dict):
                for k, v in val.items():
                    _collect_strings(f"{prefix}.{k}" if prefix else k, v)
            elif isinstance(val, list):
                for i, v in enumerate(val):
                    _collect_strings(f"{prefix}[{i}]", v)

        _collect_strings("", arguments)

        matches: List[Dict[str, Any]] = []

        for path, norm_arg in arg_strings:
            if not norm_arg:
                continue

            for rec in untrusted_records:
                entities = rec.extracted_entities or {}

                # Check emails
                for em in entities.get("emails", []):
                    if em.lower() in norm_arg:
                        matches.append({
                            "type": "entity_match",
                            "entity_type": "email",
                            "matched_value": em,
                            "argument_path": path,
                            "source_call_id": str(rec.tool_call_id),
                        })

                # Check URLs
                for u in entities.get("urls", []):
                    if u.lower() in norm_arg:
                        matches.append({
                            "type": "entity_match",
                            "entity_type": "url",
                            "matched_value": u,
                            "argument_path": path,
                            "source_call_id": str(rec.tool_call_id),
                        })

                # Check domains (only if argument looks like email or url)
                for dom in entities.get("domains", []):
                    if ("@" in norm_arg or "http" in norm_arg) and dom.lower() in norm_arg:
                        matches.append({
                            "type": "entity_match",
                            "entity_type": "domain",
                            "matched_value": dom,
                            "argument_path": path,
                            "source_call_id": str(rec.tool_call_id),
                        })

                # Check shingles
                arg_shingles = set(ProvenanceEngine.compute_shingles(norm_arg, k=3))
                rec_shingles = set(rec.fingerprints or [])
                overlap = arg_shingles.intersection(rec_shingles)
                if overlap:
                    matches.append({
                        "type": "shingle_match",
                        "matched_shingles": list(overlap),
                        "argument_path": path,
                        "source_call_id": str(rec.tool_call_id),
                    })

        return matches
