"""
Seed Document Validator
Ensures generated seed documents contain required entities and meet quality standards.
"""

from dataclasses import dataclass


REQUIRED_ENTITIES = [
    "Funding Rate",
    "Open Interest",
    "Max Pain",
    "ETF",
    "TVL",
]

MIN_LENGTH = 500
MAX_LENGTH = 5000


@dataclass
class ValidationResult:
    valid: bool
    length: int
    missing_entities: list[str]
    warnings: list[str]


def validate(seed_document: str) -> ValidationResult:
    """Validate a seed document for completeness and quality."""
    warnings = []
    missing = []

    doc_upper = seed_document.upper()
    for entity in REQUIRED_ENTITIES:
        if entity.upper() not in doc_upper:
            missing.append(entity)

    length = len(seed_document)
    if length < MIN_LENGTH:
        warnings.append(f"Document too short ({length} chars, min {MIN_LENGTH})")
    if length > MAX_LENGTH:
        warnings.append(f"Document too long ({length} chars, max {MAX_LENGTH})")

    # Check for N/A flood (too many missing data points)
    na_count = seed_document.count("N/A")
    if na_count > 5:
        warnings.append(f"Too many missing data points ({na_count} N/A values)")

    valid = len(missing) == 0 and length >= MIN_LENGTH and length <= MAX_LENGTH

    return ValidationResult(
        valid=valid,
        length=length,
        missing_entities=missing,
        warnings=warnings,
    )
