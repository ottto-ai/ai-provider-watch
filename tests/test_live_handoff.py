import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from ai_provider_watch.pipeline.live import DEFAULT_LIVE_BASE_URL, build_live_artifacts

ROOT = Path(__file__).resolve().parents[1]


def test_admission_precedes_all_fixed_writes(tmp_path):
    files = build_live_artifacts(
        ROOT,
        created_at="2026-06-14T12:00:00Z",
        feed_url=f"{DEFAULT_LIVE_BASE_URL}/feed.json",
        limit=50,
    ).artifacts
    fake = tmp_path / "aws"
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$RECEIPTS"\n')
    fake.chmod(0o700)
    receipts = tmp_path / "receipts"
    env = {
        "PATH": str(tmp_path) + os.pathsep + os.defpath,
        "PYTHONPATH": str(ROOT / "src"),
        "APW_R2_ACCOUNT_ID": "fixture",
        "APW_R2_BUCKET": "fixture",
        "RECEIPTS": str(receipts),
    }
    for case in ("valid", "invalid"):
        bundle = tmp_path / f"{case}.zip"
        with ZipFile(bundle, "w", ZIP_DEFLATED) as archive:
            for path, content in files.items():
                if case == "invalid" and path.name == "provenance.json":
                    content += " "
                archive.writestr(str(path), content)
        result = subprocess.run(
            [
                "bash",
                "-ec",
                '"$1" scripts/admit_live.py "$2" "$3" && bash scripts/publish_live.sh "$3"',
                "fixture",
                sys.executable,
                str(bundle),
                str(tmp_path / case),
            ],
            cwd=ROOT,
            env=env,
            check=False,
        )
        if case == "invalid":
            assert result.returncode != 0
            assert not receipts.exists()
            continue
        assert result.returncode == 0
        writes = receipts.read_text().splitlines()
        assert len(writes) == 22
        keys = []
        for write in writes:
            fields = write.split()
            if fields[:2] == ["s3", "cp"]:
                keys.append(fields[3].removeprefix("s3://fixture/"))
            else:
                keys.append(fields[fields.index("--key") + 1])
            assert "--cache-control public, max-age=60" in write
        assert set(keys) == {str(path) for path in files} | {f"v1/{path}" for path in files} | {
            "v1",
            "v1/",
        }
        receipts.unlink()
