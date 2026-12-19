{
  "title": "Download Compute Agent for Windows",
  "description": "Run jobs on a Windows PC. After setup the agent stays in the notification area.",
  "layout": "agent",
  "bodyClass": "compute-page",
  "name": "Windows",
  "icon": "windows",
  "weight": 20,
  "status": "",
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
    "Install QEMU with **qemu-system-aarch64** and **qemu-img** in Program Files or MSYS2.",
    "Launch **MutatingCompute.exe**, sign in and select a pool."
  ],
  "faq": [
    {
      "question": "Which file do I need?",
      "answer": "Choose x64 for 64-bit Intel and AMD PCs. Choose ARM64 for Windows on Arm."
    },
    {
      "question": "Why might SmartScreen show a warning?",
      "answer": "This version does not have a trusted publisher certificate. Check the file and its origin before running it."
    }
  ]
}
