"""Additional fields for the three account roles and migration of older profiles."""

import re

# Only identifiers declared here are used to build ALTER TABLE statements.
PROFILE_FIELDS = {
    "organization": ("学校或单位", 80),
    "department": ("院系或部门", 50),
    "major": ("专业", 50),
    "grade": ("年级", 20),
    "position": ("职务", 50),
    "phone": ("手机号", 11),
    "email": ("电子邮箱", 50),
}
PHONE = re.compile(r"1[3-9][0-9]{9}")
EMAIL = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
)


def extend_profiles(tx):
    """Add nullable columns once. Keep ambiguous old contacts for their owner to review."""
    columns = {row["name"] for row in tx.execute("PRAGMA table_info(users)")}
    for key, (_, limit) in PROFILE_FIELDS.items():
        if key not in columns:
            tx.execute(
                f"ALTER TABLE users ADD COLUMN {key} TEXT "
                f"CHECK({key} IS NULL OR length({key}) BETWEEN 1 AND {limit})"
            )
    if "phone" in columns and "email" in columns:
        return
    for row in tx.execute("SELECT id, contact FROM users WHERE contact IS NOT NULL"):
        value = row["contact"].strip()
        if PHONE.fullmatch(value):
            tx.execute("UPDATE users SET phone=? WHERE id=? AND phone IS NULL", (value, row["id"]))
        elif EMAIL.fullmatch(value):
            tx.execute("UPDATE users SET email=? WHERE id=? AND email IS NULL", (value, row["id"]))
