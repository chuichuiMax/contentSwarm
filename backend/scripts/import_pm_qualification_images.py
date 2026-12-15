"""Import masked 「家装施工交付工程师」 certificate images and bind to employees.

Match by employee name; resolve duplicate names using certificate folder / filename branch
against employee current_branch. Upload to MinIO bucket ``public`` under
``employee-qualifications/{employee_id}/``.

Usage (inside api-dev container):
  python scripts/import_pm_qualification_images.py --cert-dir /tmp/pm-certs
  python scripts/import_pm_qualification_images.py --cert-dir /tmp/pm-certs --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import mimetypes
import sys
import uuid
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

APP_ROOT = Path(__file__).resolve().parents[1]
for import_path in (APP_ROOT, APP_ROOT / "package"):
    text = str(import_path)
    if text not in sys.path:
        sys.path.insert(0, text)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def load_project_env() -> None:
    load_dotenv(APP_ROOT / ".env", override=False)
    load_dotenv(APP_ROOT.parent / ".env", override=False)


def iter_certificate_files(cert_dir: Path) -> list[Path]:
    files = [
        path
        for path in cert_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return sorted(files)


def guess_content_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "image/jpeg"


async def run_import(*, cert_dir: Path, dry_run: bool) -> int:
    from yuxi.services.pm_qualification_match import parse_certificate_file, pick_employee
    from yuxi.storage.minio import get_minio_client
    from yuxi.storage.postgres.manager import pg_manager
    from yuxi.storage.postgres.models_content import ContentEmployee

    load_project_env()
    if not cert_dir.is_dir():
        raise SystemExit(f"cert dir not found: {cert_dir}")

    files = iter_certificate_files(cert_dir)
    if not files:
        raise SystemExit(f"no images under {cert_dir}")

    pg_manager.initialize()
    await pg_manager.create_tables()
    await pg_manager.ensure_business_schema()
    await pg_manager.ensure_content_schema()

    async with pg_manager.get_async_session_context() as db:
        rows = await db.execute(
            select(ContentEmployee).where(ContentEmployee.enabled.is_(True))
        )
        employees = [
            {
                "id": item.id,
                "name": item.name,
                "current_branch": item.current_branch or "",
            }
            for item in rows.scalars().all()
        ]

    by_employee: dict[str, list[str]] = defaultdict(list)
    unmatched: list[str] = []
    ambiguous: list[str] = []

    for path in files:
        name, file_branch = parse_certificate_file(path)
        picked = pick_employee(employees, name=name, file_branch=file_branch)
        if picked is None:
            hits = [e for e in employees if e["name"] == name]
            if hits:
                ambiguous.append(f"{path.relative_to(cert_dir)} -> {name} ({len(hits)} employees)")
            else:
                unmatched.append(f"{path.relative_to(cert_dir)} -> {name} @ {file_branch}")
            continue
        by_employee[picked["id"]].append(path)

    print(f"certificates: {len(files)}")
    print(f"matched employees: {len(by_employee)}")
    print(f"unmatched files: {len(unmatched)}")
    print(f"ambiguous (name ok, branch failed): {len(ambiguous)}")
    if unmatched:
        for line in unmatched[:50]:
            print(f"  UNMATCHED {line}")
        if len(unmatched) > 50:
            print(f"  ... and {len(unmatched) - 50} more")
    if ambiguous:
        for line in ambiguous[:50]:
            print(f"  AMBIGUOUS {line}")

    if dry_run:
        print("dry-run: no upload or DB update")
        return 0

    storage = get_minio_client()
    updated = 0

    async with pg_manager.get_async_session_context() as db:
        for employee_id, paths in sorted(by_employee.items()):
            result = await db.execute(
                select(ContentEmployee).where(ContentEmployee.id == employee_id)
            )
            employee = result.scalar_one_or_none()
            if employee is None:
                continue
            urls: list[str] = []
            for path in paths:
                data = path.read_bytes()
                object_name = (
                    f"employee-qualifications/{employee_id}/{uuid.uuid4().hex}{path.suffix.lower()}"
                )
                await storage.aupload_file(
                    "public",
                    object_name,
                    data,
                    content_type=guess_content_type(path),
                )
                urls.append(f"/public/{object_name}")
            employee.pm_qualification_images = urls
            flag_modified(employee, "pm_qualification_images")
            updated += 1
        await db.commit()

    print(f"updated employees: {updated}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cert-dir",
        type=Path,
        required=True,
        help="Root folder of branch subfolders with certificate JPGs",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run_import(cert_dir=args.cert_dir.resolve(), dry_run=args.dry_run)))


if __name__ == "__main__":
    main()