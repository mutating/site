{
  "title": "Download Compute Agent for Linux",
  "description": "Run compute jobs on Ubuntu 24.04 for ARM64. The Debian package includes the Ubuntu guest image.",
  "layout": "agent",
  "bodyClass": "compute-page",
  "name": "Linux",
  "icon": "linux",
  "weight": 50,
  "status": "Alpha",
  "stores": [],
  "detail": "Ubuntu · ARM64",
  "meta": [
    {
      "label": "System",
      "value": "Ubuntu 24.04 Desktop"
    },
    {
      "label": "Processor",
      "value": "ARM64 (aarch64)"
    },
    {
      "label": "Package",
      "value": "DEB"
    }
  ],
  "steps": [
    "Run `uname -m` in a terminal. Check that it prints `aarch64` and download the DEB file.",
    "Open the download folder in a terminal and run `sudo apt install ./<filename>.deb`. Replace `<filename>.deb` with the name of the downloaded file.",
    "Launch **Mutating Compute** from the applications menu, sign in and choose a pool."
  ],
  "faq": [
    {
      "question": "Can I install this on an Intel or AMD PC?",
      "answer": "This alpha includes the Ubuntu workload image for ARM64. A computer reporting `x86_64` cannot use this package."
    },
    {
      "question": "Do I need to install QEMU separately?",
      "answer": "APT installs the required QEMU packages. Enable KVM for faster execution. Without KVM, the guest uses software emulation."
    }
  ]
}
