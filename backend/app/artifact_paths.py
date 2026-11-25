"""Create staging directories with the same access boundary as final artifacts."""
import os
import re
import tempfile
import uuid
from pathlib import Path


def staging_directory(parent, prefix):
    """Create an exclusive sibling under an existing, trusted artifact parent.

    Python's Windows mode=0700 directory creation installs a protected DACL.
    Renaming such a temporary directory publishes that private ACL unchanged.
    Normal Windows mkdir instead inherits the artifact parent's access rules;
    no additional principal receives access here. POSIX staging remains 0700.
    """
    if not isinstance(prefix, str) or not re.fullmatch(r'\.[a-z]+-', prefix):
        raise ValueError('Artifact staging prefix must be a dot-prefixed lowercase name ending in a hyphen.')
    parent = Path(parent)
    if os.name != 'nt':
        return Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    for _ in range(100):
        candidate = parent / f'{prefix}{uuid.uuid4().hex}'
        try:
            candidate.mkdir(mode=0o777)
        except FileExistsError:
            continue
        return candidate
    raise FileExistsError('Unable to allocate a unique artifact staging directory.')
