{
  "title": "Download Compute Agent for macOS",
  "description": "Share spare capacity on your Mac. The agent runs from the menu bar and starts each job in an isolated Linux environment.",
  "layout": "agent",
  "bodyClass": "compute-page",
  "name": "macOS",
  "icon": "apple",
  "weight": 10,
  "status": "",
  "stores": [],
  "detail": "Apple Silicon",
  "meta": [
    {
      "label": "System",
      "value": "macOS 15+"
    },
    {
      "label": "Processor",
      "value": "Apple Silicon"
    },
    {
      "label": "Package",
      "value": "DMG"
    }
  ],
  "steps": [
    "Download and open the **DMG** file.",
    "Drag **Compute Agent** to **Applications**. Eject the disk image and open the installed app.",
    "Sign in, choose a pool and set resource limits before you enable sharing."
  ],
  "faq": [
    {
      "question": "Does it work on an Intel Mac?",
      "answer": "This build requires an Apple Silicon processor."
    },
    {
      "question": "Why does macOS warn me about the developer?",
      "answer": "We sign the app with our own certificate. Apple has not notarized it. If macOS only warns about an unidentified developer, make sure you trust the source and compare the DMG’s SHA-256 with the value next to the download button. If they match, follow [Apple’s instructions](https://support.apple.com/guide/mac-help/mh40616/mac) in **System Settings → Privacy & Security** after the first launch attempt. If the values differ, macOS reports malware or damage, or you have doubts, leave the app closed and contact support."
    }
  ]
}
