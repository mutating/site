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
      "answer": "This release uses a local certificate. Apple has not notarized it. If macOS blocks the app, check its origin and contact support before continuing."
    }
  ]
}
