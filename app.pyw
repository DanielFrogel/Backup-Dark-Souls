"""Desktop application for backing up and restoring Dark Souls save files."""

import os
from datetime import datetime
import customtkinter as ctk
from PIL import Image
from CTkMessagebox import CTkMessagebox
import json
import shutil
import keyboard
import ctypes
import sys
from pygame import mixer
import time
import serial


class MONITORINFO(ctypes.Structure):
    """Store monitor and usable work-area coordinates returned by Windows."""

    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("rcMonitor", ctypes.wintypes.RECT),
        ("rcWork", ctypes.wintypes.RECT),
        ("dwFlags", ctypes.c_ulong),
    ]


def get_window_geometry(width=500, height=360):
    """Return Tk geometry centered on the secondary monitor when available.

    Args:
        width: Window width in pixels.
        height: Window height in pixels.

    Returns:
        A Tk-compatible geometry string such as ``500x360+1920+120``.
    """

    monitors = []

    @ctypes.WINFUNCTYPE(
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.wintypes.RECT),
        ctypes.c_long,
    )
    def enum_callback(_monitor, _device_context, _rectangle, _lparam):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if ctypes.windll.user32.GetMonitorInfoW(
            _monitor, ctypes.byref(info)
        ):
            monitors.append(info)
        return 1

    ctypes.windll.user32.EnumDisplayMonitors(
        None, None, enum_callback, 0
    )

    target = next(
        (monitor for monitor in monitors if not monitor.dwFlags & 1),
        monitors[0] if monitors else None,
    )
    if target is None:
        return f"{width}x{height}"

    work_area = target.rcWork
    monitor_width = work_area.right - work_area.left
    monitor_height = work_area.bottom - work_area.top
    x = work_area.left + (monitor_width - width) // 2
    y = work_area.top + (monitor_height - height) // 2
    return f"{width}x{height}+{x}+{y}"


def center_window_on_secondary_monitor(window):
    """Center an existing Tk window on the configured secondary monitor."""

    window.update_idletasks()
    width = window.winfo_width()
    height = window.winfo_height()
    window.geometry(get_window_geometry(width, height))


class ScrollableLabelButtonFrame(ctk.CTkScrollableFrame):
    """Scrollable list containing load and remove buttons for backup files."""

    def __init__(self, master, command_load=None, command_remove=None, **kwargs):
        """Initialize the list and retain callbacks for each backup action."""

        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)

        self.command_load = command_load
        self.command_remove = command_remove
        self.label_list = []
        self.button_load_list = []
        self.button_remove_list = []

    def add_item(self, item, n_item=None, image_load=None, image_remove=None):
        """Add a backup filename and its load/remove controls to the list."""

        label = ctk.CTkLabel(self, text=item, compound="left", padx=5, anchor="w")
        button_load = ctk.CTkButton(
            self,
            image=image_load,
            text="(F9)" if n_item == 0 else "",
            width=100,
            height=24,
        )
        button_remove = ctk.CTkButton(
            self, image=image_remove, text="", width=15, height=24
        )
        if self.command_load is not None:
            button_load.configure(command=lambda: self.command_load(item))
        if self.command_remove is not None:
            button_remove.configure(command=lambda: self.command_remove(item))
        label.grid(row=len(self.label_list), column=0, pady=(0, 10), sticky="w")
        button_load.grid(row=len(self.button_load_list), column=1, pady=(0, 10), padx=5)
        button_remove.grid(
            row=len(self.button_remove_list), column=2, pady=(0, 10), padx=5
        )
        self.label_list.append(label)
        self.button_load_list.append(button_load)
        self.button_remove_list.append(button_remove)

    def remove_item(self, item):
        """Remove the label and buttons associated with a backup filename."""

        for label, button_load, button_remove in zip(
            self.label_list, self.button_load_list, self.button_remove_list
        ):
            if item == label.cget("text"):
                label.destroy()
                button_load.destroy()
                button_remove.destroy()
                self.label_list.remove(label)
                self.button_load_list.remove(button_load)
                self.button_remove_list.remove(button_remove)
                return


def update_scrolllabel_frame(self):
    """Rebuild the backup list and create the configured backup directory."""

    try:
        self.scrollable_label_button_frame = ScrollableLabelButtonFrame(
            master=self,
            width=350,
            command_load=self.load_backup,
            command_remove=self.remove_backup,
            corner_radius=0,
        )
        self.scrollable_label_button_frame.grid(row=4, padx=0, pady=0, sticky="nsew")

        image_load = ctk.CTkImage(
            Image.open(os.path.join(self.current_dir, "assets", "load_backup.png"))
        )
        image_remove = ctk.CTkImage(
            Image.open(os.path.join(self.current_dir, "assets", "remove_backup.png"))
        )

        if os.path.exists(self.config["backup_path"]):
            lst_files = os.listdir(self.config["backup_path"])
            sorted_files = sorted(
                lst_files,
                key=lambda x: os.path.getmtime(
                    os.path.join(self.config["backup_path"], x)
                ),
                reverse=True,
            )

            if len(sorted_files) > 0:
                self.last_backup = sorted_files[0]

                for i, file in enumerate(sorted_files):
                    self.scrollable_label_button_frame.add_item(
                        file, i, image_load=image_load, image_remove=image_remove
                    )

        else:
            os.mkdir(self.config["backup_path"])
    except Exception as e:
        handle_error(f"Error updating scroll label frame: {e}")


def verify_game_folder(self) -> bool:
    """Check whether the selected save file exists and report configuration errors."""

    try:
        if os.path.exists(self.config["file_path"]):
            return True
        else:
            handle_error("Game Folder not Found!")
            return False
    except KeyError as e:
        handle_error(f"Error: Missing key in configuration: {e}")
        return False


def handle_error(error_message: str):
    """Display an error message in a modal dialog."""

    CTkMessagebox(
        message=f"Error: {error_message}", title="Error", icon="cancel", option_1="OK"
    )


def read_config(self) -> dict:
    """Load settings.json and return default configuration values on read errors."""

    settings = os.path.join(self.current_dir, "settings.json")
    try:
        with open(settings, "r") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        handle_error("Could not load settings.json. Please configure.")
        return {
            "arduino": {"port": "COM3", "baudrate": 9600},
            "ds1": {"file_path": "", "game_path": "", "backup_path": ""},
            "ds2": {"file_path": "", "game_path": "", "backup_path": ""},
            "ds3": {"file_path": "", "game_path": "", "backup_path": ""},
        }


def is_valid_file_path(file_path: str) -> bool:
    """Return True only when the path points to an existing file."""

    return os.path.exists(file_path) and os.path.isfile(file_path)


class App(ctk.CTk):
    """Main application window and backup/Arduino integration controller."""

    def __init__(self):
        """Initialize configuration, UI controls, hotkeys and Arduino polling."""

        super().__init__()

        self.current_dir = os.path.dirname(os.path.abspath(__file__))
        self.config = read_config(self)

        self.iconbitmap(str(self.current_dir + "/assets/icon.ico"))

        self.darksouls_version = self.select_version_darksouls()
        if self.darksouls_version == None:
            handle_error("Invalid Dark Souls version selected. Exiting application.")
            sys.exit(1)

        self.config = self.config[self.darksouls_version]
        self.full_config = read_config(self)
        arduino_config = self.full_config.get("arduino", {})
        self.serial_port = arduino_config.get("port", "COM3")
        self.serial_baudrate = arduino_config.get("baudrate", 9600)

        self.title("Backup Save Dark Souls")
        self.iconbitmap(os.path.join(self.current_dir, "assets", "icon.ico"))
        self.geometry(get_window_geometry())
        self.resizable(False, False)
        self.grid_rowconfigure(3, weight=0)
        self.grid_rowconfigure(4, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.button_config = ctk.CTkButton(
            master=self,
            text="Config Backup Folder and File",
            image=ctk.CTkImage(
                Image.open(os.path.join(self.current_dir, "assets", "config.png"))
            ),
            command=self.config_settings,
        )
        self.button_config.grid(row=0, sticky="new", padx=10, pady=5, columnspan=1)

        self.button_open_folder = ctk.CTkButton(
            master=self,
            text="Open Save Folder",
            image=ctk.CTkImage(
                Image.open(os.path.join(self.current_dir, "assets", "open_folder.png"))
            ),
            command=self.open_save_folder,
        )
        self.button_open_folder.grid(row=1, sticky="new", padx=10, pady=5, columnspan=1)

        self.button_new_backup = ctk.CTkButton(
            master=self,
            text="New Backup (F5)",
            image=ctk.CTkImage(
                Image.open(os.path.join(self.current_dir, "assets", "save_backup.png"))
            ),
            command=self.create_new_backup,
        )
        self.button_new_backup.grid(row=2, sticky="new", padx=10, pady=10, columnspan=1)

        self.last_backup = ""

        self.arduino_connected_image = ctk.CTkImage(
            Image.open(os.path.join(self.current_dir, "assets", "connected.png"))
        )
        self.arduino_disconnected_image = ctk.CTkImage(
            Image.open(os.path.join(self.current_dir, "assets", "disconnected.png"))
        )
        self.arduino_status = ctk.CTkLabel(
            master=self,
            text=f"Arduino: connected in {self.serial_port}...",
            image=self.arduino_disconnected_image,
            compound="left",
            anchor="w",
        )
        self.arduino_status.grid(row=5, padx=10, pady=(5, 5), sticky="w")
        self.serial_connection = None
        self.serial_buffer = bytearray()

        self.scrollable_label_button_frame = ctk.CTkFrame(master=self)
        update_scrolllabel_frame(self)
        self.after(100, self.poll_arduino)

    def select_version_darksouls(self):
        """Ask the user which Dark Souls version should be managed."""

        msg = CTkMessagebox(
            message=f"Select which version will be the backup",
            title="Dark Souls Version ",
            icon="question",
            option_1="DS3",
            option_2="DS2",
            option_3="DS1",
        )
        center_window_on_secondary_monitor(msg)

        if msg.get() == "DS1":
            return "ds1"
        elif msg.get() == "DS2":
            return "ds2"
        elif msg.get() == "DS3":
            return "ds3"
        else:
            return None

    def load_backup(self, item):
        """Restore the selected backup file after user confirmation."""

        msg = CTkMessagebox(
            message=f"Restore the backup: {item} ?",
            title="Restore Backup",
            icon="question",
            option_1="Yes",
            option_2="No",
        )

        if msg.get() == "Yes":
            try:
                shutil.copy2(
                    os.path.join(self.config["backup_path"], item),
                    self.config["file_path"],
                )
            except FileNotFoundError:
                handle_error(f"Backup file not found: {item}")
            except Exception as e:
                handle_error(f"Error restoring backup: {e}")

    def load_last_backup(self):
        """Restore the most recently created backup and play confirmation audio."""

        try:
            shutil.copy2(
                os.path.join(self.config["backup_path"], self.last_backup),
                self.config["file_path"],
            )
            msg = CTkMessagebox(
                message=f"Restore last backup: {self.last_backup}",
                title="Restore Backup",
                icon="info",
            )
            msg.attributes("-topmost", True)
            msg.attributes("-alpha", 0.8)
            msg.geometry("0+0")
            msg.overrideredirect(True)
            msg.after(5000, msg.destroy)

            mixer.init()
            mixer.music.load(self.current_dir + "/assets/load_backup.mp3")
            mixer.music.play()

            while mixer.music.get_busy():
                time.sleep(0.5)

            mixer.quit()

        except FileNotFoundError:
            handle_error(f"Backup file not found: {self.last_backup}")
        except Exception as e:
            handle_error(f"Error restoring backup: {e}")

    def remove_backup(self, item):
        """Delete the selected backup file after user confirmation."""

        msg = CTkMessagebox(
            message=f"Delete the backup: {item} ?",
            title="Delete Backup",
            icon="question",
            option_1="Yes",
            option_2="No",
        )

        if msg.get() == "Yes":
            try:
                os.remove(os.path.join(self.config["backup_path"], item))
                update_scrolllabel_frame(self)
            except FileNotFoundError:
                handle_error(f"Backup file not found: {item}")
            except Exception as e:
                handle_error(f"Error deleting backup: {e}")

    def open_save_folder(self):
        """Open the configured game folder in Windows Explorer."""

        try:
            if verify_game_folder(self):
                os.startfile(self.config["game_path"])
        except Exception as e:
            handle_error(f"Error opening save folder: {e}")

    def create_new_backup(self, from_arduino=False):
        """Copy the current save file to a timestamped backup file."""

        try:
            if verify_game_folder(self):
                backup_name = (
                    (self.config["file_path"].split("/")[-1].split(".")[0])
                    + "_"
                    + datetime.now().strftime("%d-%m-%Y_%H-%M-%S")
                    + ".SL2"
                )
                shutil.copy2(
                    self.config["file_path"],
                    os.path.join(self.config["backup_path"], backup_name),
                )
                # shutil.copy2(
                #     self.config["file_path"],
                #     "G:/Outros computadores/Meu modelo Computador/backups",
                # )
                if keyboard.is_pressed("F5") or from_arduino:
                    msg = CTkMessagebox(
                        message=f"Create backup: {backup_name}",
                        title="Backup Save",
                        icon="info",
                    )
                    msg.attributes("-topmost", True)
                    msg.attributes("-alpha", 0.8)
                    msg.geometry("0+0")
                    msg.overrideredirect(True)
                    msg.after(5000, msg.destroy)

                mixer.init()
                mixer.music.load(self.current_dir + "/assets/save_backup.mp3")
                mixer.music.play()

                while mixer.music.get_busy():
                    time.sleep(0.5)

                mixer.quit()

                update_scrolllabel_frame(self)
        except Exception as e:
            handle_error(f"Error creating new backup: {e}")

    def poll_arduino(self):
        """Maintain the serial connection and process save/load commands."""

        if self.serial_connection is None:
            try:
                self.serial_connection = serial.Serial(
                    self.serial_port, self.serial_baudrate, timeout=0
                )
                self.serial_buffer.clear()
                self.update_arduino_status(
                    connected=True, text=f"  Arduino connected in {self.serial_port}"
                )
            except (serial.SerialException, OSError) as e:
                self.update_arduino_status(
                    connected=False,
                    text=f"  Arduino disconnected ({self.serial_port}): {e}",
                )
                self.after(2000, self.poll_arduino)
                return

        try:
            waiting = self.serial_connection.in_waiting
            if waiting:
                self.serial_buffer.extend(self.serial_connection.read(waiting))
                while b"\n" in self.serial_buffer:
                    line, _, remaining = self.serial_buffer.partition(b"\n")
                    self.serial_buffer = bytearray(remaining)
                    command = line.decode("utf-8", errors="replace").strip().lower()
                    if command == "save":
                        self.create_new_backup(from_arduino=True)
                    elif command == "load":
                        self.load_last_backup()
                    elif command:
                        self.update_arduino_status(
                            connected=True,
                            text=f"Comando Arduino desconhecido: {command}",
                        )
        except (serial.SerialException, OSError) as e:
            connection = self.serial_connection
            self.serial_connection = None
            self.serial_buffer.clear()
            try:
                connection.close()
            except (serial.SerialException, OSError) as close_error:
                self.update_arduino_status(
                    connected=False,
                    text=f"Arduino desconectado: {e}; falha ao fechar: {close_error}",
                )
            else:
                self.update_arduino_status(
                    connected=False, text=f"Arduino desconectado: {e}"
                )
            self.after(2000, self.poll_arduino)
            return

        self.after(100, self.poll_arduino)

    def update_arduino_status(self, connected, text):
        """Update the Arduino status label and its connected/disconnected icon."""

        image = (
            self.arduino_connected_image
            if connected
            else self.arduino_disconnected_image
        )
        self.arduino_status.configure(text=text, image=image)

    def config_settings(self):
        """Update the selected Dark Souls version paths in settings.json."""

        try:
            backup_file = ctk.filedialog.askopenfilename(title="Select File for backup")
            if is_valid_file_path(backup_file):
                game_path = os.path.dirname(os.path.dirname(backup_file))
                settings = os.path.join(self.current_dir, "settings.json")

                with open(settings, "r") as file:
                    data = json.load(file)

                data[self.darksouls_version] = {
                    "file_path": backup_file,
                    "game_path": game_path,
                    "backup_path": os.path.join(game_path, "backup_save").replace(
                        "\\", "/"
                    ),
                }

                with open(settings, "w") as file:
                    json.dump(data, file, indent=4)

                self.full_config = data
                self.config = data[self.darksouls_version]

                update_scrolllabel_frame(self)
            else:
                handle_error(
                    "Invalid file path selected. Please choose a valid save file."
                )
        except Exception as e:
            handle_error(f"Error configuring settings: {e}")

    def on_close(self):
        """Remove global hotkeys, close the serial connection and destroy the app."""
        keyboard.remove_hotkey("F5")
        keyboard.remove_hotkey("F9")
        if self.serial_connection is not None:
            self.serial_connection.close()
        self.destroy()


if __name__ == "__main__":
    if sys.platform == "win32":
        myappid = "bkpsave.darksouls.versao1"  # Qualquer string única
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)

    ctk.set_appearance_mode("dark")
    app = App()
    keyboard.add_hotkey("F5", app.create_new_backup)
    keyboard.add_hotkey("F9", app.load_last_backup)
    app.protocol("WM_DELETE_WINDOW", app.on_close)

    app.mainloop()
