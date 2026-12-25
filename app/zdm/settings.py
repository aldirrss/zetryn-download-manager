"""User settings, stored as JSON."""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DEFAULT_PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "zdm/settings.json"


@dataclass
class Settings:
    output_root: str = "/mnt/data/ZDM"
    # Remembered so that a missing drive is not mistaken for an empty folder.
    mount_point: str = "/mnt/data"
    max_parallel: int = 2
    path: Path = field(default=DEFAULT_PATH, repr=False)

    def __post_init__(self):
        self.max_parallel = min(5, max(1, int(self.max_parallel)))

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "Settings":
        path = Path(path)
        try:
            stored = json.loads(path.read_text())
            known = {f.name for f in fields(cls)} - {"path"}
            return cls(**{k: v for k, v in stored.items() if k in known}, path=path)
        except FileNotFoundError:
            return cls(path=path)
        except (ValueError, TypeError, AttributeError):
            path.replace(path.with_name(path.name + ".bad"))
            return cls(path=path)

    def save(self) -> None:
        self.__post_init__()
        data = asdict(self)
        del data["path"]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2))
        temporary.replace(self.path)
