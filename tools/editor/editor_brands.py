"""The two editors the Editor tool drives, the Nextion Editor and the TJC
Editor, which the code calls brands (README.md).

The TJC Editor, whose program is USART HMI.exe, is the Nextion Editor with a
Chinese interface and TJC's screen models. Its controls have the Nextion
Editor's automation IDs, so the tool finds most of them the same way in both
editors. Everything the tool finds or reads by its text differs, though, so
each brand has an EditorBrand that gives those texts: the names of the
toolbar's buttons and the File menu's items, the main window's title, the
question to save, the lines of the Output panel, and the series of the
device settings.

brand_of_program tells the two editors apart by their program's file name.
This module does not need pywinauto, so its tests run with nxwright's own
Python."""
from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath
import sys

from nxwright.project.screen_models import device_id_of

# The environment variable that gives the program the tool drives (editor.py).
EDITOR_PROGRAM = "NXWRIGHT_EDITOR"
# The uninstall entries of the registry, where an editor's installer records its folder.
_UNINSTALL_KEYS = (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                   r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")


@dataclass(frozen=True)
class NewProjectNames:
    """What the tool's `new` and `change-model` commands need to know about
    an editor:
    - display_tab: the device settings' tab that shows the rotations;
    - close_project_item: the File menu's item that closes the project shown;
    - models: each series' model names, in the order of its tiles in the
      device settings, such as "TJC3224T024". A model's device ID is the
      stamp CRC of its name followed by "_011" (device_id)."""
    display_tab: str
    close_project_item: str
    models: dict


@dataclass(frozen=True)
class UpdateWindow:
    """The Update window, which an editor shows when it starts, to offer a
    newer release. The fields are automation IDs:
    - form: the window;
    - tick: the check box that stops the window from showing again for this
      release;
    - close_button: the button that closes the window."""
    form: str
    tick: str
    close_button: str


@dataclass(frozen=True)
class EditorBrand:
    """The names and texts by which the tool finds one editor's controls and
    reads its windows.

    - name: the editor, as messages say it, such as "the TJC Editor".
    - programs: the file names its program goes by, in any letter case.
    - installed_name, installed_program: the name its installer records in
      Windows' list of programs, and its program's file in the folder it
      records there.
    - title: the main window's title with no project open. With one open,
      the project's path follows in brackets: "USART HMI(C:\\demo.HMI)".
    - The main toolbar's buttons: open_button, new_button, save_button,
      compile_button, and debug_button. device_button, on another
      toolbar, opens the device settings.
    - file_menu: the File menu, and its items tft_output_item and
      save_as_item.
    - The message window with the question to save the project shown: its
      title, question_title, and its buttons, yes, no, and cancel.
    - save_dialog_word: a word in the Windows dialog that asks to save the
      project shown, which the tool answers No. It is None when the editor
      was never seen to show that dialog, so that any such dialog stops the
      command.
    - The last line of the Output panel after a compile: it starts with
      compile_succeeded or compile_failed, and after a success it gives the
      TFT file's size after file_size. An error starts with error_prefix.
    - stop_errors: errors on which a compile stops without that last line.
    - The simulator's tick box for running the last line on Enter,
      enter_tick, and its button that runs every line, run_all_button.
    - series: the series of the device settings' buttons, from left to right.
    - The memory lines of the Output panel, as regular expressions (the
      memory probe's memory_fit.py): available_memory_line,
      global_memory_line, page_memory_line, and the refusals
      overflow_line, unsupported_line, out_of_range_line, and
      temporary_line. A refusal whose form is not known yet is None, so
      that the memory probe stops on its line rather than misread it.
    - new_project: what `new` and `change-model` need, or None when the
      tool does not know this editor's device settings.
    - update_window: the Update window, which offers a newer release when
      the editor starts, or None when the editor was never seen to show one.
      The tool closes this window whenever it shows.
    - page_item: the word that the Attribute panel's component list puts
      after the page's name, as in "home(Page)".
    - toolbox: the names of the toolbox's rows, from the top.
      `add-component` finds a type's row by its place in this list. None
      when the tool does not drive this editor's toolbox.
    - adding_notice: the start of the message the editor shows when a
      component's type also adds pictures to the project, or None when no
      such message was seen. The editor adds the component only once OK is
      pressed on the message.
    - unsupported_notice: the message the editor shows when the tool clicks
      a toolbox row whose type the project's model does not have."""
    name: str
    programs: tuple
    installed_name: str
    installed_program: str
    title: str
    open_button: str
    new_button: str
    save_button: str
    compile_button: str
    debug_button: str
    device_button: str
    file_menu: str
    tft_output_item: str
    save_as_item: str
    question_title: str
    yes: str
    no: str
    cancel: str
    save_dialog_word: str
    compile_succeeded: str
    compile_failed: str
    file_size: str
    error_prefix: str
    stop_errors: tuple
    enter_tick: str
    run_all_button: str
    series: tuple
    available_memory_line: str
    global_memory_line: str
    page_memory_line: str
    overflow_line: str
    unsupported_line: str
    out_of_range_line: str
    temporary_line: str
    new_project: NewProjectNames
    update_window: UpdateWindow | None
    page_item: str
    toolbox: tuple | None
    adding_notice: str | None
    unsupported_notice: str


NEXTION_EDITOR = EditorBrand(
    name="the Nextion Editor",
    programs=("Nextion Editor.exe", "NextionEditor.exe"),
    installed_name="Nextion Editor",
    installed_program="Nextion Editor.exe",
    title="Nextion Editor",
    open_button="Open", new_button="New", save_button="Save", compile_button="Compile",
    debug_button="Debug", device_button="Device",
    file_menu="File", tft_output_item="TFT file output", save_as_item="Save as",
    question_title="Confirm", yes="Yes", no="No", cancel="Cancel",
    save_dialog_word="save",
    compile_succeeded="Compile Successful!", compile_failed="Error:Compile failed!",
    file_size="File Size:", error_prefix="Error:",
    # The errors on which the Nextion Editor 1.68.2's compile stopped without
    # writing its last line, in the order below:
    # - an error of its own, after it refused the temporary memory a QR code
    #   needs, or a command or a system variable the screen's series lacks;
    # - its refusal of a video made for another rotation than the project's;
    # - its refusals of a sound at 22050 samples a second with other than
    #   16 bits, or with more than two channels;
    # - three more errors of its own, which follow its refusal of a
    #   comparison that is too long;
    # - its refusal of a project of more than 251 pages.
    stop_errors=("Error:Destination array was not long enough",
                 "The direction of the file is inconsistent with the current engineering "
                 "display direction",
                 "(only 16 bits are supported)",
                 "Vocal Track Number Out of Effective Range",
                 "Error:Index was outside the bounds of the array",
                 "Error:Arithmetic operation resulted in an overflow",
                 "Error:Index was out of range",
                 "Error:Too many pages."),
    enter_tick="Press Enter to run the last command", run_all_button="Run all commands",
    # Basic (T), Discovery (F), Enhanced (K), Intelligent (P), and Edge (E).
    series=("T", "F", "K", "P", "E"),
    available_memory_line=r"Available Memory:(\d+)$",
    global_memory_line=r"Global Memory:(\d+)$",
    page_memory_line=r"Page:(\S+) Memory Occupied:\d+\+(\d+)=\d+$",
    overflow_line=r"Error:Page:(\S+) Error! Memory overflow:\d+\+(\d+)=\d+$",
    unsupported_line=r"Error:Unsupported component was found for this series device:"
                     r"(\w+)\.(\w+)$",
    out_of_range_line=r"Error:(\w+)\.(\w+)\.(\w+)Out of range$",
    temporary_line=r"Error:Page:(\S+) The remaining memory is not enough to run the "
                   r"temporary use of (.+?)\((-?\d+)\)",
    new_project=NewProjectNames(
        display_tab="Display",
        close_project_item="Close Project",
        # As the device settings of the Nextion Editor 1.68.2 list them.
        models={
            "T": ("NX3224T024", "NX3224T028", "NX4024T032", "NX4832T035", "NX4827T043",
                  "NX8048T050", "NX8048T070"),
            "F": ("NX3224F024", "NX3224F028", "NX4832F035"),
            "K": ("NX3224K024", "NX3224K028", "NX4024K032", "NX4832K035", "NX4827K043",
                  "NX8048K050", "NX8048K070"),
            "P": ("NX4827P043", "NX8048P043", "NX8048P050", "NX8048P070", "NX1060P070",
                  "NX1060P101"),
            "E": ("NX4848E021", "NX4848E028", "NX4848E040", "NX4880E043"),
        }),
    update_window=None,
    page_item="Page",
    # As the Nextion Editor 1.68.2 lists them. The TJC Editor 1.68.3 lists the
    # same types in the same order.
    toolbox=("Text", "Scrolling text", "Number", "Xfloat", "Button", "Progress bar", "Picture",
             "Crop", "Hotspot", "TouchCap", "Gauge", "Waveform", "Slider", "Timer", "Variable",
             "Dual-state button", "Checkbox", "Radio", "QRcode", "Switch", "ComboBox",
             "TextSelect", "SLText", "DataRecord", "FileBrowser", "FileStream", "Gmov", "Video",
             "Audio", "ExPicture"),
    # The message shown when a Gmov is added.
    adding_notice="Below pictures are added to the project:",
    unsupported_notice="This device does not support this component")

TJC_EDITOR = EditorBrand(
    name="the TJC Editor",
    programs=("USART HMI.exe",),
    installed_name="USART HMI",
    installed_program="USART HMI.exe",
    title="USART HMI",
    open_button="打开", new_button="新建", save_button="保存", compile_button="编译",
    debug_button="调试", device_button="设备",
    file_menu="文件", tft_output_item="输出生产文件", save_as_item="另存为",
    question_title="确认", yes="是", no="否", cancel="取消",
    # After its question to save, the TJC Editor 1.68.3 showed no other
    # window while it opened a project.
    save_dialog_word=None,
    compile_succeeded="编译成功!", compile_failed="错误:编译失败!",
    file_size="文件大小:", error_prefix="错误:",
    # Not known yet. Until they are, the tool counts a compile that stops
    # without its last line as ended only once its progress window has shown
    # and gone.
    stop_errors=(),
    enter_tick="敲回车执行最后一条", run_all_button="执行所有代码",
    series=("T0", "T1", "K0", "X2", "X3", "X5", "X7"),
    available_memory_line=r"总可用内存:(\d+)$",
    global_memory_line=r"全局内存占用:(\d+)$",
    page_memory_line=r"页面:(\S+) 占用内存:\d+\+(\d+)=\d+$",
    # As the TJC Editor 1.68.3 wrote them. The temporary line calls a QR code
    # "二维码控件" (QR code component), and the pattern keeps only "二维码".
    overflow_line=r"错误:页面:(\S+) 失败! 内存溢出:\d+\+(\d+)=\d+$",
    unsupported_line=r"错误:发现当前硬件系列不支持的控件：(\w+)\.(\w+)$",
    out_of_range_line=r"错误:(\w+)\.(\w+)\.(\w+)值超出范围$",
    temporary_line=r"错误:页面:(\S+) 当前页面剩余内存不够提供给(.+?)控件临时使用\((-?\d+)\)",
    new_project=NewProjectNames(
        display_tab="显示",
        close_project_item="关闭工程",
        # As the device settings of the TJC Editor 1.68.3 list them.
        models={
            "T0": ("TJC3224T022", "TJC3224T024", "TJC3224T028", "TJC4024T032", "TJC4832T035",
                   "TJC4827T043", "TJC8048T050", "TJC8048T070"),
            "T1": ("TJC2424T112", "TJC1612T118", "TJC3224T120", "TJC3224T122", "TJC3224T124",
                   "TJC3224T128", "TJC3224T132", "TJC4832T135", "TJC3232T139", "TJC4827T143",
                   "TJC4827T150"),
            "K0": ("TJC3224K022", "TJC3224K024", "TJC3224K028", "TJC4024K032", "TJC4832K035",
                   "TJC4827K043", "TJC8048K050", "TJC8048K070"),
            "X2": ("TJC4848X221", "TJC4848X228", "TJC4864X228", "TJC4880X235", "TJC4096X239",
                   "TJC4848X240", "TJC4880X240", "TJC4827X243", "TJC8048X243", "TJC4880X243",
                   "TJC4827X250", "TJC8048X250", "TJC8548X250", "TJC3696X262", "TJC4812X262",
                   "TJC8048X270", "TJC1060X270", "TJC8060X280", "TJC8048X290", "TJC1060X2A1"),
            "X3": ("TJC4848X340", "TJC4827X343", "TJC8048X343", "TJC8048X350", "TJC8548X350",
                   "TJC8048X370", "TJC1060X370", "TJC8060X380", "TJC1060X3A1"),
            "X5": ("TJC4848X540", "TJC4827X543", "TJC8048X543", "TJC8048X550", "TJC8048X570",
                   "TJC1060X570", "TJC8060X580", "TJC1060X5A1"),
            "X7": ("TJC4848X740", "TJC4827X743", "TJC8048X743", "TJC8048X750", "TJC8548X750",
                   "TJC8048X770", "TJC1060X770", "TJC8060X780", "TJC8048X790", "TJC1060X7A1",
                   "TJC8012X7A1", "TJC8060X7A4", "TJC1076X7C1", "TJC1280X7C1", "TJC1076X7F0",
                   "TJC1910X7F6"),
        }),
    # Releases older than 1.68.3 show an Update window when they start, to
    # offer 1.68.3. Its check box reads "当前版本不再提醒" (do not remind
    # for this release), and the button that closes it reads "下次再提醒"
    # (remind next time).
    update_window=UpdateWindow(form="download", tick="checkBox1", close_button="button3"),
    page_item="页面",
    # As the TJC Editor 1.68.3 lists them, the same on every series. A
    # series greys out the types it does not have, such as 视频 (video) on
    # X2, X3, and X7.
    toolbox=("文本", "滚动文本", "数字", "虚拟浮点数", "按钮", "进度条", "图片", "切图",
             "触摸热区", "触摸捕捉", "指针", "曲线/波形", "滑块", "定时器", "变量", "双态按钮",
             "复选框", "单选框", "二维码", "状态开关", "下拉框", "选择文本", "滑动文本",
             "数据记录", "文件浏览器", "文件流", "动画", "视频", "音频", "外部图片"),
    # "Added these pictures to the project:", shown when a file stream or a
    # file browser is added, for example.
    adding_notice="已向工程中添加如下图片",
    # "The hardware series selected does not support this component."
    unsupported_notice="当前所选硬件系列不支持此控件")

BRANDS = (NEXTION_EDITOR, TJC_EDITOR)


def brand_of_program(program) -> EditorBrand:
    """Returns the editor whose program is `program`, a path, by its file
    name in any letter case. Raises ValueError for a file name of neither
    editor, because the tool would not know the names to find in it."""
    name = PureWindowsPath(program).name.lower()
    for brand in BRANDS:
        if name in (known.lower() for known in brand.programs):
            return brand
    raise ValueError("%s is not a program the tool knows: it drives %s" % (program, " or ".join(
        "%s (%s)" % (brand.name, ", ".join(brand.programs)) for brand in BRANDS)))


def brand_driven(environment=None) -> EditorBrand:
    """Returns the editor the tool drives: the one whose program the
    variable EDITOR_PROGRAM gives in `environment`, or the Nextion Editor if
    that variable is not set. `environment` defaults to os.environ. Raises
    ValueError for a program of neither editor (brand_of_program)."""
    program = (os.environ if environment is None else environment).get(EDITOR_PROGRAM)
    return brand_of_program(program) if program else NEXTION_EDITOR


def installed_program(brand: EditorBrand):
    """Returns the program of the editor `brand` as its installer recorded it
    in Windows' list of programs. Returns None when the editor is not
    installed, or when the system is not Windows. To drive the TJC Editor, a
    script can set EDITOR_PROGRAM to the program this returns."""
    if sys.platform != "win32":
        return None
    # The module imports winreg only here, because Python has it only on
    # Windows and nxwright's tests load this module on every system.
    import winreg
    for key_path in _UNINSTALL_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key, winreg.EnumKey(key, index)) as entry:
                        try:
                            if winreg.QueryValueEx(entry, "DisplayName")[0] \
                                    != brand.installed_name:
                                continue
                            folder = winreg.QueryValueEx(entry, "InstallLocation")[0]
                        except OSError:
                            continue
                        program = Path(folder) / brand.installed_program
                        if program.is_file():
                            return program
        except OSError:
            continue
    return None


def device_id(model: str) -> bytes:
    """Returns the device ID that a project's manifest gives for `model`,
    such as "TJC3224T024". The ID is computed from the model's full name,
    which is `model` followed by "_011" (nxwright/project/screen_models.py,
    device_id_of)."""
    return device_id_of(model + "_011")


def model_with_device_id(models, found: bytes):
    """Returns the name among `models` whose device ID is `found`, or None."""
    return next((model for model in models if device_id(model) == bytes(found)), None)
