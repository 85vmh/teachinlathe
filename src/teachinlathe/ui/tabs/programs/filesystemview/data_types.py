from dataclasses import dataclass
from enum import Enum, auto


class LocationType(Enum):
    GENERATED = auto()
    USB_STICK = auto()
    SYNCTHING = auto()
    HOME = auto()
    MOUNTED_MEDIA = auto()


#: The image a location's tab shows, by its type (ui/common/images).
LOCATION_ICONS = {
    LocationType.GENERATED: "generated_programs_folder.svg",
    LocationType.USB_STICK: "usb-stick-folder.svg",
    LocationType.MOUNTED_MEDIA: "usb-stick-folder.svg",
    LocationType.SYNCTHING: "syncthing-folder.svg",
    LocationType.HOME: "home_folder.svg",
}

# The locations' names, as their tabs show them.
GENERATED_PROGRAMS = "Generated Programs"
USB_STICK_PROGRAMS = "USB Stick Programs"
SYNCTHING_PROGRAMS = "SyncThing Programs"
SYNCTHING_DRAWINGS = "SyncThing"
HOME = "Home"
#: The tab of the drives mounted, shown as one (FileSystemViewModel's drives_tab).
USB_STICK = "USB Stick"


@dataclass
class FileSystemEntry:
    name: str
    relative_path: str
    absolute_path: str
    is_dir: bool
    is_up: bool
    size_bytes: int          # bytes for files, 0 for directories
    item_count: int          # direct child count (dirs + .ngc files) for directories, 0 for files
    modified_timestamp: float  # Unix epoch


@dataclass
class FileSystemLocation:
    name: str
    root_path: str
    location_type: LocationType
    #: browsed folder by folder, with the path and the filters - or the
    #: files of its root alone
    browses_folders: bool = False
