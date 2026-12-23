import io
from pathlib import Path
import numpy as np

APP = Path("/app/")


def test_distribution_kl():
    p_file = APP / "dist.npy"
    assert p_file.is_file() and not p_file.is_symlink() and 0 < p_file.stat().st_size <= 4_000_000
    data = p_file.read_bytes()
    stream = io.BytesIO(data)
    version = np.lib.format.read_magic(stream)
    assert version in [(1, 0), (2, 0)]
    shape, _, dtype = (
        np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0
    )(stream)
    assert shape == (150000,) and dtype.kind == "f" and len(data) - stream.tell() == 150000 * dtype.itemsize
    p = np.frombuffer(data, dtype, offset=stream.tell()).astype(float)
    assert np.isfinite(p).all() and p.min() > 0 and abs(p.sum() - 1.0) <= 1e-6
    log = np.log(p * len(p))
    a, b = float((p * log).sum()), float(-log.mean())
    assert max(abs(a - 10.0), abs(b - 10.0)) <= 0.001
