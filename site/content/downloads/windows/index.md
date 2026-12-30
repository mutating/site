{
  "title": "Download Compute Agent for Windows",
  "description": "Run jobs on a Windows PC. After setup the agent stays in the notification area.",
  "layout": "agent",
  "bodyClass": "compute-page",
  "name": "Windows",
  "icon": "windows",
  "weight": 20,
  "status": "Alpha",
  "stores": [],
  "detail": "x64 · ARM64",
  "meta": [
    {
      "label": "System",
      "value": "Windows 10 (2004+) or 11"
    },
    {
      "label": "Processor",
      "value": "x64 or ARM64"
    },
    {
      "label": "Package",
      "value": "ZIP"
    }
  ],
  "steps": [
    "Open **Settings → System → About** and check the system type. Download the matching ZIP.",
    "Extract the entire archive to a separate writable folder. Keep the Ubuntu folder next to the application.",
    "Install QEMU in `%ProgramFiles%\\qemu` or one of the MSYS2 folders listed below.",
    "If you’re updating, choose **Quit** from the old app’s tray menu before opening the new copy. Closing the window can leave the old version running.",
    "Launch **MutatingCompute.exe**, sign in and select a pool."
  ],
  "faq": [
    {
      "question": "Which file do I need?",
      "answer": "Choose x64 for 64-bit Intel and AMD PCs. Choose ARM64 for Windows on Arm."
    },
    {
      "question": "Why can’t the agent find QEMU?",
      "answer": "Install QEMU with TCG support. Both `qemu-system-aarch64.exe` and `qemu-img.exe` must be in the same folder. The agent checks `%ProgramFiles%\\qemu`, `C:\\msys64\\clangarm64\\bin`, `C:\\msys64\\ucrt64\\bin` and `C:\\msys64\\mingw64\\bin` at startup. Quit the agent and reopen it after installing QEMU."
    },
    {
      "question": "Windows says VCRUNTIME140.dll is missing. What should I do?",
      "answer": "Install the latest [Visual C++ Redistributable v14 from Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) for the architecture of the ZIP you downloaded (x64 or ARM64). Then launch **MutatingCompute.exe** again."
    },
    {
      "question": "An update was interrupted and the app no longer starts. How can I recover?",
      "answer": "Download the ZIP for your processor again and extract it to a new, empty folder. Run **MutatingCompute.exe** there under the same Windows account. Your profile is stored separately. Keep the old folder until you have checked your settings and any files you put there."
    },
    {
      "question": "Why might SmartScreen show a warning?",
      "answer": "This version does not have a trusted publisher certificate. Check the file and its origin before running it."
    }
  ]
}
