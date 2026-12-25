#!/usr/bin/env python

"""
    Put this script in the root folder of your repo and it will
    zip up all addon folders, create a new zip in your zips folder
    and then update the md5 and addons.xml file
"""

import os
import shutil
import hashlib
import zipfile
from xml.etree import ElementTree

SCRIPT_VERSION = 2
KODI_VERSIONS = ["omega"]
IGNORE = [
    ".git",
    ".github",
    ".gitignore",
    ".DS_Store",
    "thumbs.db",
    ".idea",
    "venv",
]


def _setup_colors():
    if os.name != "nt":
        return False
    color = os.system("color")
    from ctypes import windll

    k = windll.kernel32
    console = k.SetConsoleMode(k.GetStdHandle(-11), 7)
    return color == 1 or console == 1


_COLOR_ESCAPE = "\x1b[{}m"
_COLORS = {
    "black": "30",
    "red": "31",
    "green": "4;32",
    "yellow": "3;33",
    "blue": "34",
    "magenta": "35",
    "cyan": "1;36",
    "grey": "37",
    "endc": "0",
}
_SUPPORTS_COLOR = _setup_colors()


def color_text(text, color):
    return (
        "{}{}{}".format(
            _COLOR_ESCAPE.format(_COLORS[color]),
            text,
            _COLOR_ESCAPE.format(_COLORS["endc"]),
        )
        if _SUPPORTS_COLOR
        else text
    )


def convert_bytes(num):
    """
    this function will convert bytes to MB.... GB... etc
    """
    for x in ["bytes", "KB", "MB", "GB", "TB"]:
        if num < 1024.0:
            return "%3.1f %s" % (num, x)
        num /= 1024.0


class Generator:
    """
    Generates a new addons.xml file from each addons addon.xml file
    and a new addons.xml.md5 hash file. Must be run from the root of
    the checked-out repo.
    """

    def __init__(self, release):
        self.release_path = release
        self.zips_path = os.path.join(self.release_path, "zips")
        addons_xml_path = os.path.join(self.zips_path, "addons.xml")
        md5_path = os.path.join(self.zips_path, "addons.xml.md5")

        if not os.path.exists(self.zips_path):
            os.makedirs(self.zips_path)

        self._remove_binaries()

        if self._generate_addons_file(addons_xml_path):
            print(
                "Successfully updated {}".format(color_text(addons_xml_path, "yellow"))
            )

            if self._generate_md5_file(addons_xml_path, md5_path):
                print("Successfully updated {}".format(color_text(md5_path, "yellow")))

    def _remove_binaries(self):
        """
        Removes any and all compiled Python files before operations.
        """

        for parent, dirnames, filenames in os.walk(self.release_path):
            for fn in filenames:
                if fn.lower().endswith("pyo") or fn.lower().endswith("pyc"):
                    compiled = os.path.join(parent, fn)
                    try:
                        os.remove(compiled)
                        print(
                            "Removed compiled python file: {}".format(
                                color_text(compiled, "green")
                            )
                        )
                    except OSError:
                        print(
                            "Failed to remove compiled python file: {}".format(
                                color_text(compiled, "red")
                            )
                        )
            for d in list(dirnames):
                if "pycache" in d.lower():
                    compiled = os.path.join(parent, d)
                    try:
                        shutil.rmtree(compiled)
                        dirnames.remove(d)
                        print(
                            "Removed __pycache__ cache folder: {}".format(
                                color_text(compiled, "green")
                            )
                        )
                    except OSError:
                        print(
                            "Failed to remove __pycache__ cache folder: {}".format(
                                color_text(compiled, "red")
                            )
                        )

    def _create_zip(self, folder, addon_id, version):
        """
        Creates a zip file in the zips directory for the given addon.
        """
        addon_folder = os.path.join(self.release_path, folder)
        zip_folder = os.path.join(self.zips_path, addon_id)
        if not os.path.exists(zip_folder):
            os.makedirs(zip_folder)

        final_zip = os.path.join(zip_folder, "{0}-{1}.zip".format(addon_id, version))
        if not os.path.exists(final_zip):
            parent_dir = os.path.dirname(os.path.abspath(addon_folder))
            with zipfile.ZipFile(
                final_zip, "w", compression=zipfile.ZIP_DEFLATED
            ) as zf:
                for root, dirs, files in os.walk(addon_folder):
                    dirs[:] = [d for d in dirs if d not in IGNORE]
                    files[:] = [
                        f for f in files if not any(f.startswith(i) for i in IGNORE)
                    ]

                    for f in files:
                        fullpath = os.path.join(root, f)
                        archive_name = os.path.relpath(fullpath, parent_dir)
                        zf.write(fullpath, archive_name, zipfile.ZIP_DEFLATED)

            size = convert_bytes(os.path.getsize(final_zip))
            print(
                "Zip created for {} ({}) - {}".format(
                    color_text(addon_id, "cyan"),
                    color_text(version, "green"),
                    color_text(size, "yellow"),
                )
            )

    def _copy_meta_files(self, addon_id, addon_folder):
        """
        Copy the addon.xml and relevant art files into the relevant folders in the repository.
        """

        tree = ElementTree.parse(os.path.join(self.release_path, addon_id, "addon.xml"))
        root = tree.getroot()

        copyfiles = ["addon.xml"]
        for ext in root.findall("extension"):
            if ext.get("point") in ["xbmc.addon.metadata", "kodi.addon.metadata"]:
                assets = ext.find("assets")
                if assets is None:
                    continue
                for art in [a for a in assets if a.text]:
                    copyfiles.append(os.path.normpath(art.text))

        src_folder = os.path.join(self.release_path, addon_id)
        for file in copyfiles:
            addon_path = os.path.join(src_folder, file)
            if not os.path.exists(addon_path):
                continue

            zips_path = os.path.join(addon_folder, file)
            asset_path = os.path.split(zips_path)[0]
            if not os.path.exists(asset_path):
                os.makedirs(asset_path)

            shutil.copy(addon_path, zips_path)

    def _generate_addons_file(self, addons_xml_path):
        """
        Generates a zip for each found addon, and updates the addons.xml file accordingly.
        """
        if not os.path.exists(addons_xml_path):
            addons_root = ElementTree.Element("addons")
            addons_xml = ElementTree.ElementTree(addons_root)
        else:
            addons_xml = ElementTree.parse(addons_xml_path)
            addons_root = addons_xml.getroot()

        folders = [
            i
            for i in os.listdir(self.release_path)
            if os.path.isdir(os.path.join(self.release_path, i))
            and i != "zips"
            and not i.startswith(".")
            and os.path.exists(os.path.join(self.release_path, i, "addon.xml"))
        ]

        addon_xpath = "addon[@id='{}']"
        changed = False
        for addon in folders:
            addon_id = addon
            try:
                addon_xml_path = os.path.join(self.release_path, addon, "addon.xml")
                addon_xml = ElementTree.parse(addon_xml_path)
                addon_root = addon_xml.getroot()
                addon_id = addon_root.get("id")
                version = addon_root.get("version")

                updated = False
                addon_entry = addons_root.find(addon_xpath.format(addon_id))
                if addon_entry is not None and addon_entry.get("version") != version:
                    index = addons_root.findall("addon").index(addon_entry)
                    addons_root.remove(addon_entry)
                    addons_root.insert(index, addon_root)
                    updated = True
                    changed = True
                elif addon_entry is None:
                    addons_root.append(addon_root)
                    updated = True
                    changed = True

                if updated:
                    self._create_zip(addon, addon_id, version)
                    self._copy_meta_files(addon, os.path.join(self.zips_path, addon_id))
            except Exception as e:
                print(
                    "Excluding {}: {}".format(
                        color_text(addon_id, "yellow"), color_text(e, "red")
                    )
                )

        if changed:
            addons_root[:] = sorted(addons_root, key=lambda a: a.get("id"))
            try:
                addons_xml.write(
                    addons_xml_path, encoding="utf-8", xml_declaration=True
                )
                return changed
            except Exception as e:
                print(
                    "An error occurred updating {}!\n{}".format(
                        color_text(addons_xml_path, "yellow"), color_text(e, "red")
                    )
                )
        return False

    def _generate_md5_file(self, addons_xml_path, md5_path):
        """
        Generates a new addons.xml.md5 file.
        """
        try:
            with open(addons_xml_path, "r", encoding="utf-8") as f:
                m = hashlib.md5(f.read().encode("utf-8")).hexdigest()
            self._save_file(m, file=md5_path)
            return True
        except Exception as e:
            print(
                "An error occurred updating {}!\n{}".format(
                    color_text(md5_path, "yellow"), color_text(e, "red")
                )
            )
            return False

    def _save_file(self, data, file):
        """
        Saves a file.
        """
        try:
            with open(file, "w", encoding="utf-8") as f:
                f.write(data)
        except Exception as e:
            print(
                "An error occurred saving {}!\n{}".format(
                    color_text(file, "yellow"), color_text(e, "red")
                )
            )


def write_index(release):
    """
    Copies the newest zips to the repo root and writes the index.html pages
    that Kodi's file manager can browse on GitHub Pages.
    """
    repo_zip = _publish_zip(release, "repository.balaein", ".")
    plugin = "plugin.video.balaein"
    plugin_zip = _publish_zip(release, plugin, plugin)
    _write_listing(".", [plugin + "/", repo_zip])
    _write_listing(plugin, [plugin_zip])


def _publish_zip(release, addon_id, target):
    version = ElementTree.parse(
        os.path.join(release, addon_id, "addon.xml")
    ).getroot().get("version")
    name = "{}-{}.zip".format(addon_id, version)

    os.makedirs(target, exist_ok=True)
    for old in os.listdir(target):
        if old.startswith(addon_id + "-") and old.endswith(".zip"):
            os.remove(os.path.join(target, old))
    shutil.copy(
        os.path.join(release, "zips", addon_id, name), os.path.join(target, name)
    )
    return name


def _write_listing(folder, names):
    links = "".join('<a href="{0}">{0}</a><br>\n'.format(n) for n in names)
    path = os.path.join(folder, "index.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            '<head><meta charset="utf-8"><title>balaein</title></head>\n'
            "<body>\n" + links + "</body>\n</html>\n"
        )


if __name__ == "__main__":
    for release in [r for r in KODI_VERSIONS if os.path.exists(r)]:
        print(release)
        Generator(release)
        write_index(release)
