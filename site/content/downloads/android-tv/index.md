{
  "title": "Download Compute Agent for Android TV",
  "description": "The agent requires both a 64-bit ARM processor and a 64-bit version of Android TV. You can control it with your TV remote.",
  "layout": "agent",
  "bodyClass": "compute-page",
  "name": "Android TV",
  "icon": "tv",
  "weight": 40,
  "channel": "android",
  "status": "Alpha",
  "stores": [],
  "detail": "TVs and media players",
  "meta": [
    {
      "label": "System",
      "value": "Android TV 9+ (64-bit)"
    },
    {
      "label": "Processor",
      "value": "ARM64"
    },
    {
      "label": "Package",
      "value": "APK"
    }
  ],
  "steps": [
    "Download the **APK** on your TV or transfer it using a USB drive.",
    "Open the file in a file manager and confirm installation.",
    "Launch **Compute** from the TV menu and use the remote to connect a pool."
  ],
  "faq": [
    {
      "question": "Why doesn’t Compute work on my device?",
      "answer": "If the APK won’t install, check whether your operating system is 64-bit. Manufacturers sometimes ship TV boxes with a 64-bit processor and a 32-bit operating system. For example, the [Xiaomi TV Box S (2nd Gen)](https://androidpctv.com/xiaomi-tv-box-s-2nd-gen-review/) shipped with a 32-bit version of Google TV 11.\n\nCompute runs 64-bit guest operating systems in virtual machines. This requires a 64-bit agent. If your firmware only supports 32-bit apps, the agent won’t install."
    },
    {
      "question": "Is there a separate TV package?",
      "answer": "One APK supports both phones and TVs. The interface adapts to the device."
    },
    {
      "question": "How can I check whether my system supports 64-bit apps?",
      "answer": "In a system information app, look for the list of supported ABIs. Compute requires **arm64-v8a** to appear in that list. If you see only **armeabi-v7a**, the system supports 32-bit apps only."
    }
  ]
}
