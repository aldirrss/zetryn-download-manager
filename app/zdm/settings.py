"""User settings, stored as JSON."""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .files import category, mount_point_of
from .models import Job

DEFAULT_PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "zdm/settings.json"


@dataclass
class Settings:
    output_root: str = field(default_factory=lambda: str(Path.home() / "ZDM"))
    # Remembered so that a missing drive is not mistaken for an empty folder.
    mount_point: str = ""
    max_parallel: int = 2
    ask_first: bool = True
    # Folders the owner asked to remember: category -> {"folder", "mount_point"}.
    folders: dict[str, dict[str, str]] = field(default_factory=dict)
    path: Path = field(default=DEFAULT_PATH, repr=False)

    def __post_init__(self):
        self.mount_point = self.mount_point or mount_point_of(self.output_root)
        self.max_parallel = min(5, max(1, int(self.max_parallel)))
        self.ask_first = bool(self.ask_first)
        self.folders = {name: {key: str(saved[key]) for key in ("folder", "mount_point")}
                        for name, saved in self.folders.items()}

    def remember_folder(self, name: str, folder: str | None) -> None:
        """Send new downloads of a category straight to this folder; None restores the usual one."""
        self.folders.pop(name, None)
        if folder:
            self.folders[name] = {"folder": folder, "mount_point": mount_point_of(folder)}
        self.save()

    def place(self, job: Job) -> None:
        """Use the folder remembered for the job's category, if there is one."""
        if saved := self.folders.get(category(job)):
            job.folder = job.output_root = saved["folder"]
            job.mount_point = saved["mount_point"]

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "Settings":
        path = Path(path)
        try:
            stored = json.loads(path.read_text())
            known = {f.name for f in fields(cls)} - {"path"}
            return cls(**{k: v for k, v in stored.items() if k in known}, path=path)
        except FileNotFoundError:
            return cls(path=path)
        except (ValueError, TypeError, AttributeError, KeyError):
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
