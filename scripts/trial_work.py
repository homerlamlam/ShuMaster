"""Input preparation, stop checks and rollback for paired task workspaces."""

import shutil

if __package__:
    from .local_io import file_hash
else:
    from local_io import file_hash


def check_stop(root):
    if (root.parent / (".stop-" + root.name)).is_file():
        raise RuntimeError("SHU_USER_STOP")


def source_files(src):
    return (
        path
        for path in src.iterdir()
        if path.name not in ("Dockerfile", "skills", "groundtruth")
    )


def input_snapshot(wd, expected=None):
    """Record relative paths and content, including required empty directories."""
    if not wd.is_dir() or wd.resolve() != wd.absolute():
        raise ValueError("Unexpected input directory")
    result = {}
    for path in wd.rglob("*"):
        name = path.relative_to(wd).as_posix()
        if (
            expected is not None and name not in expected
        ) or path.resolve() != path.absolute():
            raise ValueError("Unexpected input path")
        if path.is_dir():
            result[name] = None
        else:
            result[name] = file_hash(path)
    return result


def prepare_work(root, arm, k, *, destination=None):
    src = root / "source" / k / "environment"
    wd = destination or root / arm / k
    wd.mkdir()
    for f in source_files(src):
        dest = wd / f.name
        if k == "lab-unit-harmonization":
            dest = wd / "environment" / f.name
        if f.is_dir():
            shutil.copytree(f, dest)
        else:
            shutil.copyfile(f, dest)
    if k.startswith("manufacturing-") or k in (
        "exam-block-sequencing",
        "lake-warming-attribution",
        "ada-bathroom-plan-repair",
    ):
        (wd / "output").mkdir(exist_ok=True)


def check_inputs(work, expected, arm, task):
    """Only pristine inputs may be used for a first attempt or a retry."""
    if not isinstance(expected, dict):
        raise RuntimeError(f"Missing input snapshot: {arm} {task}")
    try:
        actual = input_snapshot(work, expected)
    except ValueError as exc:
        raise RuntimeError(f"Unexpected input files: {arm} {task}") from exc
    if actual != expected:
        raise RuntimeError(f"Changed input files: {arm} {task}")


def install_work(stage, files, archive, rollback):
    """Register the reverse move immediately. The caller commits the whole batch."""
    archive.mkdir(parents=True, exist_ok=True)
    for name, item in files.items():
        if item.exists():
            backup = item.rename(archive / name)
            rollback.callback(backup.rename, item)
    work = stage.rename(files["work"])
    rollback.callback(work.rename, stage)
